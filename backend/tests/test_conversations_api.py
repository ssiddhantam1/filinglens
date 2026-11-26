import json
import uuid
from typing import Any, cast

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.users import current_user
from app.db.models import User
from app.db.session import make_session_factory
from app.main import create_app
from app.providers.base import ProviderError
from tests.fakes import PDF_BYTES, FakeChat, FakeParser, fake_providers, signed_in
from tests.test_questions_api import FILING, ask


def client_with_filing(settings, **providers) -> TestClient:
    app = create_app(settings, parser=FakeParser(FILING), providers=fake_providers(**providers))
    client = signed_in(app)
    client.post("/filings", files={"file": ("acme.pdf", PDF_BYTES, "application/pdf")})
    return client


def answered(client: TestClient, question: str, conversation_id: str | None = None) -> Any:
    body = {"question": question, "conversation_id": conversation_id}
    response = client.post("/questions", json=body)
    assert response.status_code == 200, response.text
    return ask_events(response.text)[-1]


def ask_events(text: str) -> list[Any]:
    return [json.loads(block.split("data: ", 1)[1]) for block in text.strip().split("\n\n")]


def become_someone_else(client: TestClient, settings) -> None:
    with make_session_factory(settings).begin() as session:
        other = User(id=uuid.uuid4())
        session.add(other)
    cast(FastAPI, client.app).dependency_overrides[current_user] = lambda: other.id


def test_a_question_starts_a_conversation_named_after_it(settings):
    client = client_with_filing(settings)

    done = answered(client, "Why did net sales rise?")

    [listed] = client.get("/conversations").json()
    assert listed["id"] == done["conversation_id"]
    assert listed["title"] == "Why did net sales rise?"


def test_a_long_first_question_is_shortened_for_the_title(settings):
    client = client_with_filing(settings)

    answered(client, "net sales " * 40)

    [listed] = client.get("/conversations").json()
    assert len(listed["title"]) == 80
    assert listed["title"].endswith("…")


def test_a_later_question_continues_the_conversation(settings):
    client = client_with_filing(settings)
    first = answered(client, "Why did net sales rise?")

    second = answered(client, "And hardware?", first["conversation_id"])

    assert second["conversation_id"] == first["conversation_id"]
    read = client.get(f"/conversations/{first['conversation_id']}").json()
    assert [a["question"] for a in read["answers"]] == ["Why did net sales rise?", "And hardware?"]
    assert read["title"] == "Why did net sales rise?"


def test_conversations_are_listed_with_the_latest_activity_first(settings):
    client = client_with_filing(settings)
    older = answered(client, "Older?")["conversation_id"]
    newer = answered(client, "Newer?")["conversation_id"]
    assert [c["id"] for c in client.get("/conversations").json()] == [newer, older]

    answered(client, "More about the older one?", older)

    assert [c["id"] for c in client.get("/conversations").json()] == [older, newer]


def _shown(citations: list[Any]) -> list[Any]:
    # chunk_id and caption serve the agent and are not saved with Evidence.
    keys = ("kind", "text", "location", "figures")
    return [(c["marker"], [c["evidence"][k] for k in keys]) for c in citations]


def test_a_reopened_answer_matches_what_was_streamed(settings):
    chat = FakeChat("Sales rose 9,999 [2].")
    client = client_with_filing(settings, chat=chat)
    done = answered(client, "Why did net sales rise?")

    [saved] = client.get(f"/conversations/{done['conversation_id']}").json()["answers"]

    assert saved["id"] == done["answer_id"]
    for key in ("content", "figures", "unsupported", "uncited", "skipped"):
        assert saved[key] == done[key]
    assert _shown(saved["citations"]) == _shown(done["citations"])
    assert [c["marker"] for c in saved["citations"]] == [2]
    assert saved["figures"]


def test_deleting_a_conversation_removes_its_answers(settings):
    client = client_with_filing(settings)
    done = answered(client, "Why did net sales rise?")
    answered(client, "Again?", done["conversation_id"])
    kept = answered(client, "Another?")["conversation_id"]

    response = client.delete(f"/conversations/{done['conversation_id']}")

    assert response.status_code == 204
    assert [c["id"] for c in client.get("/conversations").json()] == [kept]
    assert client.get(f"/conversations/{done['conversation_id']}").status_code == 404
    assert client.get(f"/answers/{done['answer_id']}").status_code == 404


def test_another_analyst_cannot_see_continue_or_delete_a_conversation(settings):
    chat = FakeChat()
    client = client_with_filing(settings, chat=chat)
    mine = answered(client, "Why did net sales rise?")["conversation_id"]
    asked = len(chat.calls)
    become_someone_else(client, settings)

    assert client.get("/conversations").json() == []
    assert client.get(f"/conversations/{mine}").status_code == 404
    assert client.delete(f"/conversations/{mine}").status_code == 404
    continued = client.post("/questions", json={"question": "Mine?", "conversation_id": mine})
    assert continued.status_code == 404
    assert len(chat.calls) == asked


def test_a_failed_answer_leaves_no_empty_conversation(settings):
    chat = FakeChat("Half ", error=ProviderError("Groq stopped before finishing."))
    client = client_with_filing(settings, chat=chat)

    ask(client)

    assert client.get("/conversations").json() == []


@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("get", "/conversations"),
        ("get", f"/conversations/{uuid.uuid4()}"),
        ("delete", f"/conversations/{uuid.uuid4()}"),
    ],
)
def test_conversations_need_a_session(settings, method, path):
    client = TestClient(create_app(settings, providers=fake_providers()))

    assert client.request(method, path).status_code == 401
