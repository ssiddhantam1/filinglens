import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Literal

import httpx
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings
from app.providers.base import ChatModel, Embedder, Reranker, WebSearcher
from app.providers.budget import DailyBudget
from app.providers.cache import CachedEmbedder
from app.providers.cloudflare import EMBED_MODEL, CloudflareAI
from app.providers.llm import FallbackChat, OpenAICompatibleChat
from app.providers.web import DdgsSearcher


@dataclass(frozen=True)
class Providers:
    embedder: Embedder
    reranker: Reranker
    chat: ChatModel  # writes Answers
    sql_chat: ChatModel  # writes table queries
    small_chat: ChatModel  # routes, grades and verifies
    web: WebSearcher


# "answer" is the plain path's model call and keeps its settings. The others are the agent's.
Task = Literal["answer", "sql", "small"]


def groq_chat(
    settings: Settings,
    task: Task = "answer",
    max_wait: float = 0,
    transport: httpx.BaseTransport | None = None,
    sleep: Callable[[float], None] = time.sleep,
    on_usage: Callable[[str, int, int], None] | None = None,
) -> ChatModel:
    return OpenAICompatibleChat(
        "Groq",
        settings.groq_base_url,
        settings.groq_api_key.get_secret_value(),
        settings.groq_small_model if task == "small" else settings.groq_model,
        _max_tokens(settings, task),
        transport=transport,
        reasoning_effort=None if task == "answer" else "low",
        max_wait=max_wait,
        sleep=sleep,
        on_usage=on_usage,
    )


def _max_tokens(settings: Settings, task: Task) -> int:
    return settings.max_small_tokens if task == "small" else settings.max_answer_tokens


def real_providers(
    settings: Settings,
    sessions: sessionmaker[Session],
    transport: httpx.BaseTransport | None = None,  # for the chat models, in tests
) -> Providers:
    cloudflare = CloudflareAI(
        account_id=settings.cloudflare_account_id,
        api_token=settings.cloudflare_api_token.get_secret_value(),
        base_url=settings.cloudflare_base_url,
        budget=DailyBudget(sessions, "cloudflare", settings.cloudflare_daily_neurons),
    )

    def with_fallback(task: Task) -> FallbackChat:
        openrouter = OpenAICompatibleChat(
            "OpenRouter",
            settings.openrouter_base_url,
            settings.openrouter_api_key.get_secret_value(),
            settings.openrouter_model,
            _max_tokens(settings, task),
            transport=transport,
        )
        models = [groq_chat(settings, task, transport=transport), openrouter]
        if settings.gemini_api_key.get_secret_value():
            models.append(
                OpenAICompatibleChat(
                    "Gemini",
                    settings.gemini_base_url,
                    settings.gemini_api_key.get_secret_value(),
                    settings.gemini_model,
                    _max_tokens(settings, task),
                    transport=transport,
                    reasoning_effort=settings.gemini_reasoning_effort,
                )
            )
        return FallbackChat(models)

    embedder: Embedder = cloudflare
    if settings.embedding_cache:
        embedder = CachedEmbedder(cloudflare, sessions, EMBED_MODEL)

    return Providers(
        embedder=embedder,
        reranker=cloudflare,
        chat=with_fallback("answer"),
        sql_chat=with_fallback("sql"),
        small_chat=with_fallback("small"),
        web=DdgsSearcher(),
    )
