"""The three caches: embeddings, whole Answers, and (for Eval runs) model replies."""

import json

import pytest
from sqlalchemy import text

from app.answering import cache as answer_cache
from app.db.session import make_session_factory
from app.ingestion.blocks import TextBlock
from app.main import create_app
from app.providers.base import ChatMessage, ProviderError
from app.providers.cache import CachedEmbedder
from evals.model_cache import ModelCache
from evals.runner import Meter
from tests.fakes import (
    FakeChat,
    FakeEmbedder,
    FakeParser,
    FakeSmallChat,
    FakeWeb,
    fake_providers,
    signed_in,
)

# ---- embeddings


def test_the_same_text_is_embedded_once(settings):
    inner = FakeEmbedder()
    embedder = CachedEmbedder(inner, make_session_factory(settings), "model-a")

    first = embedder.embed(["net sales", "revenue", "net sales"])
    again = embedder.embed(["revenue", "net sales", "profit"])

    assert inner.embedded == ["net sales", "revenue", "profit"]
    assert first[0] == first[2] == again[1]
    assert again[0] == first[1]


def test_another_model_embeds_the_text_again(settings):
    inner = FakeEmbedder()
    sessions = make_session_factory(settings)

    CachedEmbedder(inner, sessions, "model-a").embed(["net sales"])
    CachedEmbedder(inner, sessions, "model-b").embed(["net sales"])

    assert inner.embedded == ["net sales", "net sales"]


def test_a_failed_embedding_is_not_remembered(settings):
    inner = FakeEmbedder(fail_after=0)
    embedder = CachedEmbedder(inner, make_session_factory(settings), "model-a")
    with pytest.raises(ProviderError):
        embedder.embed(["net sales"])
    inner.fail_after = None

    assert len(embedder.embed(["net sales"])) == 1


# ---- whole Answers


def application(settings, **providers):
    chat = providers.setdefault("chat", FakeChat("Net sales rose [1]."))
    app = create_app(
        settings,
        parser=FakeParser([TextBlock("Net sales rose.", 1, (0, 0, 1, 1))]),
        providers=fake_providers(**providers),
    )
    client = signed_in(app)
    upload(client)
    return client, chat


def upload(client, content: bytes = b"%PDF-1.7 a"):
    client.post("/filings", files={"file": ("a.pdf", content, "application/pdf")})


def ask(client, question="Did net sales rise?"):
    text = client.post("/questions", json={"question": question}).text
    events = [block.split("\n") for block in text.strip().split("\n\n")]
    return [(e[0].removeprefix("event: "), json.loads(e[1].removeprefix("data: "))) for e in events]


def test_the_same_question_is_answered_from_the_cache(settings):
    client, chat = application(settings)
    first = ask(client)[-1][1]

    events = ask(client, "  did NET sales   rise ")

    second = events[-1][1]
    assert len(chat.calls) == 1
    assert (second["content"], second["citations"]) == (first["content"], first["citations"])
    assert second["cached"] is True and first["cached"] is False
    assert second["answer_id"] != first["answer_id"]
    assert any("saved answer" in data.get("message", "") for _, data in events)
    [kept] = client.get(f"/conversations/{second['conversation_id']}").json()["answers"]
    assert kept["content"] == first["content"]


def test_a_cache_hit_shows_in_the_trace(settings):
    client, _ = application(settings)
    ask(client)

    done = ask(client)[-1][1]

    steps = client.get(f"/traces/{done['trace_id']}").json()["steps"]
    assert [s["name"] for s in steps] == ["answer", "cache hit"]
    assert steps[1]["output"]["answer"] == done["content"]
    assert steps[1]["parent_id"] == steps[0]["id"]


def test_uploading_a_filing_clears_the_cache(settings):
    client, chat = application(settings)
    ask(client)

    upload(client, b"%PDF-1.7 b")
    ask(client)

    assert len(chat.calls) == 2


def test_removing_a_filing_misses_the_cache(settings):
    client, chat = application(settings)
    upload(client, b"%PDF-1.7 b")
    ask(client)
    with make_session_factory(settings).begin() as session:
        session.execute(text("DELETE FROM filings WHERE id IN (SELECT id FROM filings LIMIT 1)"))

    ask(client)

    assert len(chat.calls) == 2


def test_changed_prompts_miss_the_cache(settings, monkeypatch):
    client, chat = application(settings)
    ask(client)
    monkeypatch.setattr(answer_cache, "CODE_VERSION", "another")

    ask(client)

    assert len(chat.calls) == 2


def test_another_model_or_setting_misses_the_cache(settings):
    client, _ = application(settings)
    ask(client)
    changed, chat = application(settings.model_copy(update={"groq_model": "other"}))

    ask(changed)

    assert len(chat.calls) == 1


@pytest.mark.parametrize("question", ["Who is the CEO today?", "What is the current stock price?"])
def test_a_question_about_the_present_is_never_cached(settings, question):
    client, chat = application(settings)
    ask(client, question)
    ask(client, question)

    assert len(chat.calls) == 2


def test_an_answer_from_the_web_is_never_cached(settings):
    small = FakeSmallChat(route=('{"routes": ["web"]}',))
    client, chat = application(settings, small_chat=small, web=FakeWeb("Sales rose."))
    ask(client, "Any news?")
    ask(client, "Any news?")

    assert len(chat.calls) == 2


def test_an_answer_with_a_step_passed_over_is_not_cached(settings):
    small = FakeSmallChat(error=ProviderError("busy"))
    client, chat = application(settings, small_chat=small)
    ask(client)
    ask(client)

    assert len(chat.calls) == 2


def test_the_answer_cache_can_be_turned_off(settings):
    client, chat = application(settings.model_copy(update={"answer_cache": False}))
    ask(client)
    ask(client)

    assert len(chat.calls) == 2


# ---- model replies, for Eval runs

MESSAGES: list[ChatMessage] = [{"role": "user", "content": "Hello?"}]


def cached(settings, inner, meter, identity="model-a"):
    return ModelCache(make_session_factory(settings), meter).wrap(inner, identity)


def test_an_identical_prompt_reuses_the_reply_and_counts_its_tokens(settings):
    meter = Meter()
    cache = ModelCache(make_session_factory(settings), meter)

    class Counting(FakeChat):
        def stream(self, messages):
            yield from super().stream(messages)
            cache.used("model-a", 100, 10)

    inner = Counting("Hi.")
    chat = cache.wrap(inner, "model-a")
    assert "".join(chat.stream(MESSAGES)) == "Hi."
    meter.start()

    assert "".join(chat.stream(MESSAGES)) == "Hi."

    assert len(inner.calls) == 1
    assert meter.tokens == {"model-a": {"prompt": 100, "completion": 10}}
    assert meter.reused == 1


def test_another_prompt_or_model_is_asked(settings):
    meter, inner = Meter(), FakeChat("Hi.")
    list(cached(settings, inner, meter).stream(MESSAGES))
    list(cached(settings, inner, meter).stream([ChatMessage(role="user", content="Bye?")]))
    list(cached(settings, inner, meter, "model-b").stream(MESSAGES))

    assert len(inner.calls) == 3


def test_a_retry_asks_again_and_replaces_a_bad_reply(settings):
    meter, inner = Meter(), FakeChat(replies=["nonsense", "Good."])
    chat = cached(settings, inner, meter)
    list(chat.stream(MESSAGES))
    meter.retrying = True

    assert "".join(chat.stream(MESSAGES)) == "Good."
    meter.retrying = False
    assert "".join(chat.stream(MESSAGES)) == "Good."
    assert len(inner.calls) == 2


def test_a_reply_that_failed_is_not_remembered(settings):
    meter = Meter()
    inner = FakeChat("Half", error=ProviderError("cut off"))
    with pytest.raises(ProviderError):
        list(cached(settings, inner, meter).stream(MESSAGES))
    inner.error = None

    list(cached(settings, inner, meter).stream(MESSAGES))

    assert len(inner.calls) == 2


def age(settings, hours: int) -> None:
    with make_session_factory(settings).begin() as session:
        session.execute(
            text("UPDATE answer_cache SET created_at = created_at - make_interval(hours => :h)"),
            {"h": hours},
        )


def kept(settings) -> int:
    with make_session_factory(settings)() as session:
        return session.execute(text("SELECT count(*) FROM answer_cache")).scalar_one()


@pytest.mark.parametrize(("hours", "asked_again"), [(23, False), (25, True)])
def test_a_kept_answer_is_reused_for_one_day_only(settings, hours, asked_again):
    client, chat = application(settings)
    ask(client)
    age(settings, hours)

    ask(client)

    assert len(chat.calls) == (2 if asked_again else 1)
    assert kept(settings) == 1  # an expired Answer is replaced, not left beside the new one


def test_how_long_answers_are_kept_can_be_set(settings):
    client, chat = application(settings.model_copy(update={"answer_cache_hours": 48}))
    ask(client)
    age(settings, 25)

    ask(client)

    assert len(chat.calls) == 1


def test_expired_answers_are_removed_when_the_app_starts(settings):
    client, _ = application(settings)
    ask(client)
    age(settings, 25)

    with signed_in(create_app(settings, providers=fake_providers())):
        assert kept(settings) == 0


def test_a_vector_holding_a_whole_number_is_kept(settings):
    class Whole(FakeEmbedder):
        def embed(self, texts):
            return [[0, 0.5, 1] for _ in texts]  # as JSON gives 0 and 1

    embedder = CachedEmbedder(Whole(), make_session_factory(settings), "model-a")

    assert embedder.embed(["net sales", "revenue"]) == [[0.0, 0.5, 1.0]] * 2
    assert embedder.embed(["net sales"]) == [[0.0, 0.5, 1.0]]
