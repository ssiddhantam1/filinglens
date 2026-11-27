"""Chat models reached through the OpenAI-style API that Groq, Gemini and OpenRouter share."""

import json
import logging
import time
from collections.abc import Callable, Iterator, Sequence
from typing import Any

import httpx

from app.providers.base import BUSY, RATE_LIMITED, ChatMessage, ChatModel, ProviderError

log = logging.getLogger(__name__)


class OpenAICompatibleChat:
    def __init__(
        self,
        name: str,
        base_url: str,
        api_key: str,
        model: str,
        max_tokens: int,
        transport: httpx.BaseTransport | None = None,
        reasoning_effort: str | None = None,
        max_wait: float = 0,  # seconds it may wait out a rate limit, once
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self._name, self._api_key = name, api_key
        self._model, self._max_tokens = model, max_tokens
        self._reasoning_effort = reasoning_effort
        self._max_wait, self._sleep = max_wait, sleep
        self._client = httpx.Client(base_url=base_url, transport=transport, timeout=60)

    def stream(self, messages: Sequence[ChatMessage]) -> Iterator[str]:
        try:
            yield from self._stream(messages)
        except _RateLimited as limited:  # nothing has been said yet
            if not 0 < limited.wait <= self._max_wait:
                raise
            self._sleep(limited.wait)
            yield from self._stream(messages)

    def _stream(self, messages: Sequence[ChatMessage]) -> Iterator[str]:
        if not self._api_key:
            raise ProviderError(f"No {self._name} API key is set in .env.")
        body: dict[str, Any] = {
            "model": self._model,
            "messages": list(messages),
            "max_tokens": self._max_tokens,
            "temperature": 0,
            "stream": True,
        }
        if self._reasoning_effort:
            body["reasoning_effort"] = self._reasoning_effort
        headers = {"Authorization": f"Bearer {self._api_key}"}
        said = False
        try:
            with self._client.stream(
                "POST", "chat/completions", json=body, headers=headers
            ) as response:
                if response.status_code == 429:
                    log.warning("%s refused (status 429).", self._name)
                    raise _RateLimited(RATE_LIMITED, _seconds(response))
                if response.status_code == 503:
                    log.warning("%s refused (status 503).", self._name)
                    raise ProviderError(BUSY)
                if not response.is_success:
                    raise ProviderError(f"{self._name} refused (status {response.status_code}).")
                for line in response.iter_lines():
                    if not line.startswith("data:"):
                        continue
                    data = line.removeprefix("data:").strip()
                    if data == "[DONE]":
                        if not said:
                            raise ProviderError(f"{self._name} sent an empty reply.")
                        return
                    event = json.loads(data)
                    if "error" in event:
                        raise ProviderError(f"{self._name} failed while replying.")
                    for choice in event.get("choices", []):
                        if piece := choice.get("delta", {}).get("content"):
                            said = True
                            yield piece
                        if choice.get("finish_reason") == "length":
                            raise ProviderError(f"{self._name} ran out of room mid-answer.")
                # A reply that stops without saying it is finished was cut off.
                raise ProviderError(f"{self._name} stopped before finishing.")
        except (httpx.HTTPError, json.JSONDecodeError) as error:
            raise ProviderError(f"{self._name} could not be reached.") from error


class _RateLimited(ProviderError):
    def __init__(self, message: str, wait: float) -> None:
        super().__init__(message)
        self.wait = wait


def _seconds(response: httpx.Response) -> float:
    try:
        return float(response.headers.get("retry-after", ""))
    except ValueError:
        return 0


class FallbackChat:
    """Tries each model in turn, moving on only while nothing has been said yet."""

    def __init__(self, models: Sequence[ChatModel]) -> None:
        self._models = models

    def stream(self, messages: Sequence[ChatMessage]) -> Iterator[str]:
        failure = ProviderError("No chat model is configured.")
        for model in self._models:
            started = False
            try:
                for piece in model.stream(messages):
                    started = True
                    yield piece
                return
            except ProviderError as error:
                if started:
                    raise
                log.warning("Chat model unavailable: %s", error)
                failure = error
        raise failure
