"""Cloudflare Workers AI: bge-m3 embeddings and bge reranking."""

import time
from collections.abc import Callable, Sequence
from typing import Any

import httpx
from openinference.semconv.trace import SpanAttributes

from app import tracing
from app.providers.base import BUSY, RATE_LIMITED, BudgetExhausted, ProviderError
from app.providers.budget import DailyBudget

EMBED_MODEL = "@cf/baai/bge-m3"
RERANK_MODEL = "@cf/baai/bge-reranker-base"
# Neurons per million input tokens, from Cloudflare's pricing page (checked 2026-11-26).
NEURONS_PER_MILLION = {EMBED_MODEL: 1075, RERANK_MODEL: 283}
DAILY_ALLOCATION_SPENT = 3036  # error code; also sent with status 429
BATCH_SIZE = 16
ATTEMPTS = 4


class CloudflareAI:
    def __init__(
        self,
        account_id: str,
        api_token: str,
        base_url: str,
        budget: DailyBudget,
        transport: httpx.BaseTransport | None = None,
        sleep: Callable[[float], object] = time.sleep,
    ) -> None:
        self._account_id, self._api_token = account_id, api_token
        self._budget, self._sleep = budget, sleep
        self._client = httpx.Client(base_url=base_url, transport=transport, timeout=60)

    def embed(self, texts: Sequence[str]) -> list[list[float]]:
        vectors: list[list[float]] = []
        for start in range(0, len(texts), BATCH_SIZE):
            batch = list(texts[start : start + BATCH_SIZE])
            result = self._run(EMBED_MODEL, {"text": batch}, sum(map(len, batch)))
            vectors.extend(result["data"])
        return vectors

    def rerank(self, question: str, texts: Sequence[str]) -> list[float]:
        if not texts:
            return []
        body = {"query": question, "contexts": [{"text": text} for text in texts]}
        # The question is read once with each text.
        characters = sum(len(question) + len(text) for text in texts)
        scores = {
            item["id"]: item["score"]
            for item in self._run(RERANK_MODEL, body, characters)["response"]
        }
        return [scores.get(index, 0.0) for index in range(len(texts))]

    def _run(self, model: str, body: dict[str, Any], characters: int) -> dict[str, Any]:
        name, kind = ("rerank", "RERANKER") if model == RERANK_MODEL else ("embed", "EMBEDDING")
        with tracing.step(name, kind, {SpanAttributes.LLM_MODEL_NAME: model}) as span:
            tracing.note(span, given={"model": model, **body})
            result = self._call(model, body, characters)
            if model == EMBED_MODEL:  # the numbers themselves say nothing to a reader
                vectors = result["data"]
                size = len(vectors[0]) if vectors else 0
                tracing.note(span, made={"vectors": len(vectors), "dimensions": size})
            else:
                tracing.note(span, made={"scores": result["response"]})
            return result

    def _call(self, model: str, body: dict[str, Any], characters: int) -> dict[str, Any]:
        if not (self._account_id and self._api_token):
            raise ProviderError("Set CLOUDFLARE_ACCOUNT_ID and CLOUDFLARE_API_TOKEN in .env.")
        self._budget.spend(characters / 4 * NEURONS_PER_MILLION[model] / 1_000_000)
        url = f"accounts/{self._account_id}/ai/run/{model}"
        headers = {"Authorization": f"Bearer {self._api_token}"}
        failure = ""
        for attempt in range(ATTEMPTS):
            if attempt:
                self._sleep(2**attempt)
            try:
                response = self._client.post(url, json=body, headers=headers)
            except httpx.TransportError as error:
                failure = type(error).__name__
                continue
            if response.is_success:
                result: dict[str, Any] = response.json()["result"]
                return result
            if DAILY_ALLOCATION_SPENT in _error_codes(response):
                raise BudgetExhausted(
                    "Cloudflare says today's free allocation is used up. It resets at midnight UTC."
                )
            failure = f"status {response.status_code}"
            if response.status_code not in (408, 429) and response.status_code < 500:
                break
        if failure == "status 429":
            raise ProviderError(RATE_LIMITED)
        if failure == "status 503":
            raise ProviderError(BUSY)
        raise ProviderError(f"Cloudflare Workers AI failed ({failure}).")


def _error_codes(response: httpx.Response) -> list[int]:
    try:
        return [error.get("code") for error in response.json().get("errors", [])]
    except (ValueError, AttributeError):
        return []
