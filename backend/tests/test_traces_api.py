"""The steps of each Answer, kept for its analyst and read through the HTTP API."""

import json

import httpx
from fastapi.testclient import TestClient
from sqlalchemy import text

from app.ingestion.blocks import TextBlock
from app.main import create_app
from app.providers.llm import OpenAICompatibleChat
from app.tablequery.load import load
from tests.fakes import FakeChat, FakeParser, FakeSmallChat, fake_providers, signed_in
from tests.sec_data import quarter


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
    assert [t["trace_id"] for t in listed] == [second["trace_id"], first["trace_id"]]
    assert [t["answer_id"] for t in listed] == [second["answer_id"], first["answer_id"]]
    assert len(second["trace_id"]) == 32
    assert listed[0]["tokens"] == 28
    assert listed[0]["ms"] > 0
    assert listed[0]["errors"] == 0


def test_a_trace_gives_each_step_in_order_with_its_timing_model_and_evidence(settings):
    _, client = application(settings)
    answer = ask(client)

    trace = client.get(f"/traces/{answer['trace_id']}").json()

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

    steps = client.get(f"/traces/{answer['trace_id']}").json()["steps"]

    errors = [s["error"] for s in steps if s["error"]]
    assert errors and "refused (status 500)" in errors[0]
    assert client.get("/traces").json()[0]["errors"] == len(errors)


def test_traces_are_kept_with_the_log_and_phoenix_both_off(settings):
    _, client = application(settings.model_copy(update={"trace_log": False}))
    answer = ask(client)

    assert client.get(f"/traces/{answer['trace_id']}").json()["steps"]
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
    assert other.get(f"/traces/{answer['trace_id']}").status_code == 404


def test_traces_need_a_signed_in_analyst(settings):
    app = create_app(settings, providers=fake_providers())

    assert TestClient(app).get("/traces").status_code == 401


def test_deleting_a_conversation_deletes_its_traces(settings):
    _, client = application(settings)
    answer = ask(client)

    client.delete(f"/conversations/{answer['conversation_id']}")

    assert client.get("/traces").json() == []


def steps_of(client: TestClient, answer: dict) -> dict:
    trace = client.get(f"/traces/{answer['trace_id']}").json()
    return {step["name"]: step for step in trace["steps"]}


def test_every_step_shows_what_it_was_given_and_what_it_made(settings):
    _, client = application(settings)
    answer = ask(client)

    steps = steps_of(client, answer)

    for name in ("answer", "route", "search", "retrieval", "grade", "write", "check"):
        assert steps[name]["input"] and steps[name]["output"], name
    assert steps["answer"]["input"] == {"question": "Did net sales rise?"}
    assert steps["answer"]["output"]["answer"] == "Net sales rose [1]."
    assert steps["route"]["output"]["routes"] == ["filings"]
    [found] = steps["search"]["output"]["found"]["your Filings"]
    assert (found["from"], found["text"]) == ("a.pdf, page 1", "Net sales rose.")
    prompt = steps["write"]["input"]["prompt"]
    assert "[1] (a.pdf, page 1) Net sales rose." in prompt[1]["content"]
    assert steps["write"]["output"]["answer"] == "Net sales rose [1]."


def test_retrieval_shows_each_ranking_with_scores(settings):
    _, client = application(settings)

    steps = steps_of(client, ask(client))

    [dense] = steps["dense search"]["output"]["ranked"]
    [keyword] = steps["keyword search"]["output"]["ranked"]
    [fused] = steps["fusion"]["output"]["ranked"]
    for row in (dense, keyword, fused):
        assert (row["rank"], row["filing"], row["page"]) == (1, "a.pdf", 1)
        assert isinstance(row["score"], float)
    final = steps["retrieval"]["output"]
    assert final["reranked"] is True
    assert final["chosen"][0]["text"] == "Net sales rose."


def test_a_model_call_shows_its_messages_reply_and_reasoning(settings):
    chunks = [
        {"choices": [{"delta": {"reasoning": "The table says so."}}]},
        {"choices": [{"delta": {"content": "Yes [1]."}, "finish_reason": "stop"}]},
    ]
    body = "".join(f"data: {json.dumps(c)}\n\n" for c in chunks) + "data: [DONE]\n\n"
    chat = OpenAICompatibleChat(
        "Groq",
        "https://groq.test/v1",
        "key",
        "some-model",
        max_tokens=900,
        transport=httpx.MockTransport(lambda _: httpx.Response(200, text=body)),
    )
    _, client = application(settings, chat=chat)

    call = steps_of(client, ask(client))["chat some-model"]

    assert call["input"]["messages"][1]["role"] == "user"
    assert call["output"] == {
        "reply": "Yes [1].",
        "reasoning": "The table says so.",
        "finish_reason": "stop",
    }


def test_the_sql_and_each_failed_attempt_are_shown(settings):
    settings = settings.model_copy(update={"sec_database_path": settings.data_dir / "sec.duckdb"})
    load([quarter(settings.data_dir / "quarter.zip")], settings.sec_database)
    sql = FakeChat(replies=["DROP TABLE facts", "SELECT company, value, unit FROM facts LIMIT 1"])
    small = FakeSmallChat(route=('{"routes": ["table"]}',))
    _, client = application(settings, small_chat=small, sql_chat=sql)

    query = steps_of(client, ask(client))["table query"]

    first, second = query["output"]["attempts"]
    assert first["sql"] == "DROP TABLE facts" and first["problem"]
    assert second["rows"] == 1 and "problem" not in second
    assert query["output"]["rows"][0].startswith("company: ACME CORP")
    assert "problem" in first and "rows" not in first


def test_long_values_are_cut_and_keys_are_never_stored(settings):
    secret = "gsk_" + "a1B2" * 10
    long = f"My key is {secret}. " + "word " * 20_000
    _, client = application(settings, chat=groq(reply=long))

    steps = steps_of(client, ask(client))

    stored = json.dumps(list(steps.values()))
    assert secret not in stored and "[removed]" in stored
    for step in steps.values():
        for field in ("input", "output"):
            assert len(json.dumps(step[field]).encode()) <= 22_000, (step["name"], field)


def test_a_failed_question_keeps_a_trace_and_names_it_in_the_error(settings):
    _, client = application(settings, chat=groq(status=500))

    error = ask(client)

    assert "refused (status 500)" in error["message"]
    [listed] = client.get("/traces").json()
    assert listed["trace_id"] == error["trace_id"]
    assert listed["answer_id"] is None
    assert "refused (status 500)" in listed["error"]
    steps = steps_of(client, error)
    assert "refused (status 500)" in steps["chat some-model"]["error"]
    assert "refused" in steps["answer"]["output"]["error"]


def test_a_saved_answer_names_its_trace(settings):
    _, client = application(settings)
    answer = ask(client)

    [kept] = client.get(f"/conversations/{answer['conversation_id']}").json()["answers"]

    assert kept["trace_id"] == answer["trace_id"]


def test_traces_older_than_the_retention_are_removed(settings):
    app, client = application(settings)
    old = ask(client, "Old?")
    with app.state.sessions.begin() as session:
        session.execute(text("UPDATE traces SET created_at = now() - interval '31 days'"))

    new = ask(client, "New?")

    assert [t["trace_id"] for t in client.get("/traces").json()] == [new["trace_id"]]
    assert client.get(f"/traces/{old['trace_id']}").status_code == 404
    [kept] = client.get(f"/conversations/{old['conversation_id']}").json()["answers"]
    assert kept["trace_id"] is None  # the Answer stays
