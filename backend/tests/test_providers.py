"""Which chat models are asked, and in what order, against a fake HTTP transport."""

import json

import httpx
import pytest
from pydantic import SecretStr

from app.db.session import make_session_factory
from app.providers.base import ProviderError
from app.providers.factory import real_providers

QUESTION = [{"role": "user", "content": "Hi"}]
GROQ, GEMINI = "api.groq.com", "generativelanguage.googleapis.com"
OPENROUTER = "openrouter.ai"


def server(**statuses: int):
    """Answers each Provider with its status, saying its own host when that is 200."""
    requests: list[httpx.Request] = []

    def handle(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        host = request.url.host
        name = {GROQ: "groq", GEMINI: "gemini", OPENROUTER: "openrouter"}[host]
        said = {"choices": [{"delta": {"content": host}}]}
        body = f"data: {json.dumps(said)}\n\ndata: [DONE]\n\n"
        return httpx.Response(statuses.get(name, 200), text=body)

    return requests, httpx.MockTransport(handle)


def chats(settings, transport, gemini_key: str = "gem-key", **changes):
    keyed = settings.model_copy(
        update={
            "groq_api_key": SecretStr("groq-key"),
            "gemini_api_key": SecretStr(gemini_key),
            "openrouter_api_key": SecretStr("router-key"),
            **changes,
        }
    )
    return real_providers(keyed, make_session_factory(keyed), transport=transport)


@pytest.mark.parametrize("task", ["chat", "sql_chat", "small_chat"])
def test_gemini_answers_when_groq_and_openrouter_cannot(settings, task):
    requests, transport = server(groq=429, openrouter=429)

    reply = "".join(getattr(chats(settings, transport), task).stream(QUESTION))

    assert reply == GEMINI
    assert [r.url.host for r in requests] == [GROQ, OPENROUTER, GEMINI]
    request = requests[-1]
    assert str(request.url) == (
        "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions"
    )
    assert request.headers["authorization"] == "Bearer gem-key"
    body = json.loads(request.content)
    assert body["model"] == "gemma-4-31b-it"
    assert body["reasoning_effort"] == "minimal"


def test_gemini_is_not_asked_while_openrouter_answers(settings):
    requests, transport = server(groq=429)

    reply = "".join(chats(settings, transport).chat.stream(QUESTION))

    assert reply == OPENROUTER
    assert [r.url.host for r in requests] == [GROQ, OPENROUTER]


def test_without_a_gemini_key_the_last_refusal_is_reported_as_before(settings):
    requests, transport = server(groq=429, openrouter=429)
    keyless = chats(settings, transport, gemini_key="")

    with pytest.raises(ProviderError, match="rate limited"):
        "".join(keyless.chat.stream(QUESTION))

    assert [r.url.host for r in requests] == [GROQ, OPENROUTER]


def test_the_gemini_model_and_effort_can_be_changed(settings):
    requests, transport = server(groq=429, openrouter=429)
    changed = chats(
        settings, transport, gemini_model="gemini-3.1-flash-lite", gemini_reasoning_effort="low"
    )

    "".join(changed.chat.stream(QUESTION))

    body = json.loads(requests[-1].content)
    assert (body["model"], body["reasoning_effort"]) == ("gemini-3.1-flash-lite", "low")
