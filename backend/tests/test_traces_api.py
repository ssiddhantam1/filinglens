"""The steps of each Answer, kept for its analyst and read through the HTTP API."""

import json

import httpx
from fastapi.testclient import TestClient

from app.ingestion.blocks import TextBlock
from app.main import create_app
from app.providers.llm import OpenAICompatibleChat
from tests.fakes import FakeParser, FakeSmallChat, fake_providers, signed_in


def groq(status: int = 200, reply: str = "Net sales rose [1].") -> OpenAICompatibleChat:
    chunks = [
        {"choices": [{"delta": {"content": reply}}]},
        {"choices": [], "usage": {"prompt_tokens": 22, "completion_tokens": 6}},
    ]
    body = "".join(f"data: {json.dumps(c)}\n\n" for c in chunks) + "data: [DONE]\n\n"
    return OpenAICompatibleChat(
        "Groq",
        "https://groq.test/v1",
        "key",
        "some-model",
        max_tokens=900,
        transport=httpx.MockTransport(lambda _: httpx.Response(status, text=body)),
    )


def application(settings, **providers):
    app = create_app(
        settings,
        parser=FakeParser([TextBlock("Net sales rose.", 1, (0, 0, 1, 1))]),
        providers=fake_providers(**{"chat": groq(), **providers}),
    )
    client = signed_in(app)
    client.post("/filings", files={"file": ("a.pdf", b"%PDF-1.7 a", "application/pdf")})
    return app, client


def ask(client: TestClient, question: str = "Did net sales rise?") -> dict:
    response = client.post("/questions", json={"question": question})
    last = response.text.strip().split("\n\n")[-1]
    return json.loads(last.split("data: ", 1)[1])


def test_recent_answers_are_listed_newest_first_with_their_totals(settings):
    _, client = application(settings)
    first, second = ask(client, "First?"), ask(client, "Second?")

    listed = client.get("/traces").json()

    assert [t["question"] for t in listed] == ["Second?", "First?"]
    assert [t["answer_id"] for t in listed] == [second["answer_id"], first["answer_id"]]
    assert listed[0]["tokens"] == 28
    assert listed[0]["ms"] > 0
    assert listed[0]["errors"] == 0


def test_a_trace_gives_each_step_in_order_with_its_timing_model_and_evidence(settings):
    _, client = application(settings)
    answer = ask(client)

    trace = client.get(f"/traces/{answer['answer_id']}").json()

    assert trace["question"] == "Did net sales rise?"
    steps = trace["steps"]
    names = [s["name"] for s in steps]
    assert names[0] == "answer"
    in_order = ["route", "search", "retrieval", "grade", "write", "chat some-model", "check"]
    assert [n for n in names if n in in_order] == in_order
    assert "number check" in names
    assert not any(n.startswith(("_", "Runnable")) for n in names)  # the graph's own plumbing
    found = {s["name"]: s for s in steps}
    assert found["retrieval"]["evidence"] == 1
    assert found["retrieval"]["parent_id"] == found["search"]["id"]
    model = found["chat some-model"]
    assert (model["model"], model["prompt_tokens"], model["completion_tokens"]) == (
        "some-model",
        22,
        6,
    )
    assert found["number check"]["detail"] == "no figures"
    assert found["answer"]["started_ms"] == 0
    assert found["write"]["started_ms"] >= found["search"]["started_ms"]


def test_a_step_that_failed_and_was_passed_over_shows_its_error(settings):
    small = groq(status=500)
    _, client = application(settings, small_chat=small)
    answer = ask(client)

    steps = client.get(f"/traces/{answer['answer_id']}").json()["steps"]

    errors = [s["error"] for s in steps if s["error"]]
    assert errors and "refused (status 500)" in errors[0]
    assert client.get("/traces").json()[0]["errors"] == len(errors)


def test_traces_are_kept_with_the_log_and_phoenix_both_off(settings):
    _, client = application(settings.model_copy(update={"trace_log": False}))
    answer = ask(client)

    assert client.get(f"/traces/{answer['answer_id']}").json()["steps"]
    assert not (settings.data_dir / "traces").exists()


def test_an_analyst_sees_only_their_own_traces(settings):
    app, client = application(settings, small_chat=FakeSmallChat())
    answer = ask(client)
    app.dependency_overrides.clear()
    other = TestClient(app)
    for email in ("first@example.com", "second@example.com"):  # the first owns the default's
        other.cookies.clear()
        other.post("/auth/register", json={"email": email, "password": "a long password"})

    assert other.get("/traces").json() == []
    assert other.get(f"/traces/{answer['answer_id']}").status_code == 404


def test_traces_need_a_signed_in_analyst(settings):
    app = create_app(settings, providers=fake_providers())

    assert TestClient(app).get("/traces").status_code == 401


def test_deleting_a_conversation_deletes_its_traces(settings):
    _, client = application(settings)
    answer = ask(client)

    client.delete(f"/conversations/{answer['conversation_id']}")

    assert client.get("/traces").json() == []
