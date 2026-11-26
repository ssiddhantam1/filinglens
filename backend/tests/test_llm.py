"""The chat adapters against a fake HTTP transport."""

import json

import httpx
import pytest

from app.providers.base import ChatMessage, ProviderError
from app.providers.llm import FallbackChat, OpenAICompatibleChat

QUESTION: list[ChatMessage] = [{"role": "user", "content": "Hello?"}]


def sse(*pieces: str) -> httpx.Response:
    chunks: list[dict] = [{"choices": [{"delta": {"role": "assistant"}}]}]
    chunks += [{"choices": [{"delta": {"content": piece}}]} for piece in pieces]
    chunks.append({"choices": [], "usage": {"total_tokens": 3}})
    body = ": keep-alive\n\n" + "".join(f"data: {json.dumps(c)}\n\n" for c in chunks)
    return httpx.Response(200, text=body + "data: [DONE]\n\n")


def chat(name: str, handler, key: str = "key") -> OpenAICompatibleChat:
    return OpenAICompatibleChat(
        name,
        f"https://{name.lower()}.test/v1",
        key,
        "some-model",
        max_tokens=900,
        transport=httpx.MockTransport(handler),
    )


def test_streams_the_reply_piece_by_piece():
    requests: list[httpx.Request] = []

    def handler(request):
        requests.append(request)
        return sse("Net ", "sales.")

    assert list(chat("Groq", handler).stream(QUESTION)) == ["Net ", "sales."]
    [request] = requests
    assert str(request.url) == "https://groq.test/v1/chat/completions"
    assert request.headers["authorization"] == "Bearer key"
    body = json.loads(request.content)
    assert body["messages"] == QUESTION
    assert (body["model"], body["stream"], body["max_tokens"]) == ("some-model", True, 900)


@pytest.mark.parametrize("status", [429, 500, 401])
def test_falls_back_when_the_primary_refuses(status):
    model = FallbackChat(
        [
            chat("Groq", lambda _: httpx.Response(status)),
            chat("OpenRouter", lambda _: sse("From the fallback.")),
        ]
    )

    assert list(model.stream(QUESTION)) == ["From the fallback."]


def test_falls_back_when_the_primary_cannot_be_reached_or_has_no_key():
    def unreachable(request):
        raise httpx.ConnectError("no route", request=request)

    model = FallbackChat(
        [
            chat("Groq", unreachable, key=""),
            chat("Groq", unreachable),
            chat("OpenRouter", lambda _: sse("Ok.")),
        ]
    )

    assert list(model.stream(QUESTION)) == ["Ok."]


def test_reports_failure_when_every_provider_refuses():
    model = FallbackChat(
        [chat(name, lambda _: httpx.Response(429)) for name in ("Groq", "OpenRouter")]
    )

    with pytest.raises(ProviderError, match="OpenRouter"):
        list(model.stream(QUESTION))


def test_an_error_inside_a_started_stream_is_not_retried_elsewhere():
    def broken(_):
        said = {"choices": [{"delta": {"content": "Half"}}]}
        failed = {"error": {"code": 502}}
        body = "".join(f"data: {json.dumps(event)}\n\n" for event in (said, failed))
        return httpx.Response(200, text=body)

    model = FallbackChat([chat("Groq", broken), chat("OpenRouter", lambda _: sse("Other."))])
    stream = model.stream(QUESTION)

    assert next(stream) == "Half"
    with pytest.raises(ProviderError):
        next(stream)


@pytest.mark.parametrize(
    ("said", "reason"), [("Half an ans", "length"), ("", "stop")], ids=["cut off", "empty"]
)
def test_a_reply_that_is_cut_off_or_empty_is_a_failure(said, reason):
    def handler(_):
        event = {"choices": [{"delta": {"content": said}, "finish_reason": reason}]}
        return httpx.Response(200, text=f"data: {json.dumps(event)}\n\ndata: [DONE]\n\n")

    with pytest.raises(ProviderError):
        list(chat("Groq", handler).stream(QUESTION))
