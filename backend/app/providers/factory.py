from dataclasses import dataclass

from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings
from app.providers.base import ChatModel, Embedder, Reranker
from app.providers.budget import DailyBudget
from app.providers.cloudflare import CloudflareAI
from app.providers.llm import FallbackChat, OpenAICompatibleChat


@dataclass(frozen=True)
class Providers:
    embedder: Embedder
    reranker: Reranker
    chat: ChatModel


def real_providers(settings: Settings, sessions: sessionmaker[Session]) -> Providers:
    cloudflare = CloudflareAI(
        account_id=settings.cloudflare_account_id,
        api_token=settings.cloudflare_api_token.get_secret_value(),
        base_url=settings.cloudflare_base_url,
        budget=DailyBudget(sessions, "cloudflare", settings.cloudflare_daily_neurons),
    )
    chat = FallbackChat(
        [
            OpenAICompatibleChat(
                "Groq",
                settings.groq_base_url,
                settings.groq_api_key.get_secret_value(),
                settings.groq_model,
                settings.max_answer_tokens,
            ),
            OpenAICompatibleChat(
                "OpenRouter",
                settings.openrouter_base_url,
                settings.openrouter_api_key.get_secret_value(),
                settings.openrouter_model,
                settings.max_answer_tokens,
            ),
        ]
    )
    return Providers(embedder=cloudflare, reranker=cloudflare, chat=chat)
