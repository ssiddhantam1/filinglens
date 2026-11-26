"""Chat models reached through the OpenAI-style API that Groq and OpenRouter share."""

import json
import logging
from collections.abc import Iterator, Sequence

import httpx

from app.providers.base import ChatMessage, ChatModel, ProviderError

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
    ) -> None:
        self._name, self._api_key = name, api_key
        self._model, self._max_tokens = model, max_tokens
        self._client = httpx.Client(base_url=base_url, transport=transport, timeout=60)

    def stream(self, messages: Sequence[ChatMessage]) -> Iterator[str]:
        if not self._api_key:
            raise ProviderError(f"No {self._name} API key is set in .env.")
        body = {
            "model": self._model,
            "messages": list(messages),
            "max_tokens": self._max_tokens,
            "temperature": 0,
            "stream": True,
        }
        headers = {"Authorization": f"Bearer {self._api_key}"}
        said = False
        try:
            with self._client.stream(
                "POST", "chat/completions", json=body, headers=headers
            ) as response:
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
