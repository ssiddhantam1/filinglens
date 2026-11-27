"""Chat models reached through the OpenAI-style API that Groq, Gemini and OpenRouter share."""

import json
import logging
import time
from collections.abc import Callable, Iterator, Sequence
from dataclasses import dataclass, field
from typing import Any

import httpx
from openinference.semconv.trace import MessageAttributes, SpanAttributes
from opentelemetry.trace import Span

from app import tracing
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
        # Told the model, prompt tokens and reply tokens of each reply that says.
        on_usage: Callable[[str, int, int], None] | None = None,
    ) -> None:
        self._name, self._api_key = name, api_key
        self._model, self._max_tokens = model, max_tokens
        self._reasoning_effort = reasoning_effort
        self._max_wait, self._sleep = max_wait, sleep
        self._on_usage = on_usage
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
        span = tracing.start(f"chat {self._model}", "LLM", self._described(messages))
        given = {"model": self._model, "max_tokens": self._max_tokens, "messages": list(messages)}
        if self._reasoning_effort:
            given["reasoning_effort"] = self._reasoning_effort
        tracing.note(span, given=given)
        reply = _Reply()
        try:
            for piece in self._request(messages, span, reply):
                reply.said.append(piece)
                yield piece
        except Exception as error:
            tracing.failed(span, error)
            raise
        finally:
            tracing.note(span, made=reply.made())
            span.end()

    def _described(self, messages: Sequence[ChatMessage]) -> dict[str, Any]:
        described: dict[str, Any] = {
            SpanAttributes.LLM_MODEL_NAME: self._model,
            SpanAttributes.LLM_PROVIDER: self._name.lower(),
        }
        for number, message in enumerate(messages):
            prefix = f"{SpanAttributes.LLM_INPUT_MESSAGES}.{number}."
            described[prefix + MessageAttributes.MESSAGE_ROLE] = message["role"]
            content = tracing.redacted(message["content"])
            described[prefix + MessageAttributes.MESSAGE_CONTENT] = content
        return described

    def _used(self, event: dict[str, Any], span: Span) -> None:
        # OpenAI's place for it, or Groq's.
        usage = event.get("usage") or (event.get("x_groq") or {}).get("usage")
        if not usage:
            return
        prompt = int(usage.get("prompt_tokens") or 0)
        completion = int(usage.get("completion_tokens") or 0)
        span.set_attribute(SpanAttributes.LLM_TOKEN_COUNT_PROMPT, prompt)
        span.set_attribute(SpanAttributes.LLM_TOKEN_COUNT_COMPLETION, completion)
        span.set_attribute(SpanAttributes.LLM_TOKEN_COUNT_TOTAL, prompt + completion)
        if self._on_usage:
            self._on_usage(self._model, prompt, completion)

    def _request(
        self, messages: Sequence[ChatMessage], span: Span, reply: "_Reply"
    ) -> Iterator[str]:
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
                    self._used(event, span)
                    for choice in event.get("choices", []):
                        reply.heard(choice)
                        if piece := choice.get("delta", {}).get("content"):
                            said = True
                            yield piece
                        if choice.get("finish_reason") == "length":
                            raise ProviderError(f"{self._name} ran out of room mid-answer.")
                # A reply that stops without saying it is finished was cut off.
                raise ProviderError(f"{self._name} stopped before finishing.")
        except (httpx.HTTPError, json.JSONDecodeError) as error:
            raise ProviderError(f"{self._name} could not be reached.") from error


@dataclass
class _Reply:
    """What a model sent back, for the trace."""

    said: list[str] = field(default_factory=list)
    reasoning: list[str] = field(default_factory=list)
    finish_reason: str | None = None

    def heard(self, choice: dict[str, Any]) -> None:
        # Groq's reasoning models send their thinking beside the reply.
        if thought := choice.get("delta", {}).get("reasoning"):
            self.reasoning.append(str(thought))
        self.finish_reason = choice.get("finish_reason") or self.finish_reason

    def made(self) -> dict[str, str]:
        made = {"reply": "".join(self.said)}
        if self.reasoning:
            made["reasoning"] = "".join(self.reasoning)
        if self.finish_reason:
            made["finish_reason"] = self.finish_reason
        return made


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
