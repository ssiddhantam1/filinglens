"""Tracing: a local log of every step, and the same spans sent to Phoenix when it is on."""

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import httpx
import pytest

from app import tracing
from app.db.models import DEFAULT_USER_ID
from app.ingestion.blocks import TextBlock
from app.main import create_app
from app.providers.llm import OpenAICompatibleChat
from tests.fakes import FakeParser, fake_providers, signed_in


def groq(reply: httpx.Response) -> OpenAICompatibleChat:
    return OpenAICompatibleChat(
        "Groq",
        "https://groq.test/v1",
        "key",
        "some-model",
        max_tokens=900,
        transport=httpx.MockTransport(lambda _: reply),
    )


def said(text: str) -> httpx.Response:
    chunks = [
        {"choices": [{"delta": {"content": text}}]},
        {"choices": [], "usage": {"prompt_tokens": 22, "completion_tokens": 6}},
    ]
    body = "".join(f"data: {json.dumps(c)}\n\n" for c in chunks)
    return httpx.Response(200, text=body + "data: [DONE]\n\n")


def asked(settings, reply: httpx.Response):
    app = create_app(
        settings,
        parser=FakeParser([TextBlock("Net sales rose.", 1, (0, 0, 1, 1))]),
        providers=fake_providers(chat=groq(reply)),
    )
    client = signed_in(app)
    client.post("/filings", files={"file": ("a.pdf", b"%PDF-1.7 a", "application/pdf")})
    events = list(app.state.answering.answer("Did net sales rise?", DEFAULT_USER_ID))
    return events[-1]


def lines(settings):
    log = settings.data_dir / "traces" / "trace.jsonl"
    return [json.loads(line) for line in log.read_text().splitlines()]


def test_each_step_of_an_answer_is_logged_under_one_trace(settings):
    done = asked(settings, said("Net sales rose [1]."))

    logged = lines(settings)
    steps = {line["step"]: line for line in logged}
    assert {"answer", "route", "search", "write", "check", "retrieval", "chat some-model"} <= set(
        steps
    )
    assert len({line["trace_id"] for line in logged}) == 1
    assert steps["answer"]["answer_id"] == done.data["answer_id"]
    model = steps["chat some-model"]
    assert (model["model"], model["prompt_tokens"], model["completion_tokens"]) == (
        "some-model",
        22,
        6,
    )
    assert model["parent_id"] == steps["write"]["span_id"]
    assert steps["retrieval"]["parent_id"] == steps["search"]["span_id"]
    assert all(line["ms"] >= 0 and line["error"] is None for line in logged)


def test_the_log_holds_no_question_or_answer_text(settings):
    asked(settings, said("Net sales rose [1]."))

    assert "net sales" not in (settings.data_dir / "traces" / "trace.jsonl").read_text().lower()


def test_a_failed_model_call_is_logged_with_its_error(settings):
    asked(settings, httpx.Response(500))

    [failed] = [line for line in lines(settings) if line["step"] == "chat some-model"]
    assert "refused (status 500)" in failed["error"]


def test_with_the_log_off_and_no_endpoint_nothing_is_written(settings):
    asked(settings.model_copy(update={"trace_log": False}), said("Yes [1]."))

    assert not (settings.data_dir / "traces").exists()


@pytest.fixture
def collector():
    received: list[tuple[str, bytes]] = []

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            received.append((self.path, self.rfile.read(int(self.headers["content-length"]))))
            self.send_response(200)
            self.end_headers()

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}/v1/traces", received
    tracing.setup(None)  # before the collector goes, so nothing more is sent to it
    server.shutdown()


def test_the_same_spans_are_sent_to_the_collector_when_one_is_set(settings, collector):
    endpoint, received = collector

    asked(settings.model_copy(update={"tracing_endpoint": endpoint}), said("Yes [1]."))
    tracing.flush()

    assert received and all(path == "/v1/traces" for path, _ in received)
    assert any(b"some-model" in body for _, body in received)
