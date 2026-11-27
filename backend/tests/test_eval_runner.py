"""The Eval run, with fake Providers: scoring, saving and carrying on after a stop."""

import pytest

from app.ingestion.blocks import TextBlock
from app.main import create_app
from app.providers.base import RATE_LIMITED, ProviderError
from evals.cache import RunStore
from evals.questions import Question
from evals.run import ingest
from evals.runner import Meter, Paused, Runner
from tests.fakes import FakeChat, FakeParser, FakeReranker, FakeSmallChat, fake_providers

PAGE = "dev/pdf/ETR/2008/page_1.pdf"
ASKED = [
    Question("q1", "lookup", "What was interest?", "19.5", sources=(PAGE,), answers=(19.5,)),
    Question("q2", "unanswerable", "What was revenue in 2031?", "unknown"),
]
JUDGED = '{"correct": true, "claims": [{"claim": "c", "cites": [1], "supported_by": [1]}]}'


class Setup:
    """Two modes over one loaded page, with chat models that count their calls."""

    def __init__(self, settings, tmp_path, chat=None, judge=None, small=None, reranker=None):
        self.chat = chat or FakeChat("It was 19.5 [1].")
        self.judge = judge or FakeChat(JUDGED)
        self.meter = Meter()
        providers = fake_providers(
            chat=self.chat,
            small_chat=small or FakeSmallChat(),
            reranker=reranker or FakeReranker(),
        )
        parser = FakeParser([TextBlock("Interest was 19.5.", 1, (0, 0, 1, 1))])
        self.apps = {
            mode: create_app(
                settings.model_copy(update={"agent": mode == "agent"}),
                parser=parser,
                providers=self.meter.watch(providers),
            )
            for mode in ("hybrid", "agent")
        }
        page = tmp_path / "page_1.pdf"
        page.write_bytes(b"%PDF-1.7 one")
        ingest(self.apps["hybrid"], {PAGE: page})
        self.store = RunStore(tmp_path / "run")
        self.waits: list[float] = []

    def runner(self):
        return Runner(
            self.apps, self.store, self.judge, self.meter, pause=0, sleep=self.waits.append
        )


def test_every_question_is_answered_and_judged_in_every_mode(settings, tmp_path):
    setup = Setup(settings, tmp_path)

    unfinished = setup.runner().run(ASKED)

    assert unfinished == {}
    saved = setup.store.load(ASKED)
    assert set(saved) == {(m, q) for m in ("hybrid", "agent") for q in ("q1", "q2")}
    record = saved[("agent", "q1")]
    assert record["answer"] == "It was 19.5 [1]."
    assert record["evidence"][0]["location"]["filing_name"] == "ETR-2008-page_1.pdf"
    assert record["figures"] == [{"text": "19.5", "status": "verified", "markers": [1]}]
    assert record["judgement"]["correct"] is True
    assert record["seconds"] >= 0


def test_a_second_run_calls_no_model_again(settings, tmp_path):
    setup = Setup(settings, tmp_path)
    setup.runner().run(ASKED)
    calls = (len(setup.chat.calls), len(setup.judge.calls))

    setup.runner().run(ASKED)

    assert (len(setup.chat.calls), len(setup.judge.calls)) == calls


def test_a_rate_limit_pauses_the_run_and_the_next_run_carries_on(settings, tmp_path):
    chat = FakeChat("It was 19.5 [1].")
    setup = Setup(
        settings, tmp_path, chat=chat, judge=FakeChat("", error=ProviderError(RATE_LIMITED))
    )

    with pytest.raises(Paused, match="rate limited"):
        setup.runner().run(ASKED)

    answered = len(chat.calls)
    assert answered == 1  # nothing further is asked once a limit is reached
    setup.judge = FakeChat(JUDGED)
    setup.runner().run(ASKED[:1])
    assert len(chat.calls) == answered + 1  # only the agent's Answer was still missing
    assert setup.store.load(ASKED)[("hybrid", "q1")]["judgement"]


def test_a_changed_question_is_asked_again_and_a_changed_expectation_only_judged(
    settings, tmp_path
):
    setup = Setup(settings, tmp_path)
    setup.runner().run(ASKED[:1])
    answers, judgements = len(setup.chat.calls), len(setup.judge.calls)

    expected = Question("q1", "lookup", "What was interest?", "20", sources=(PAGE,), answers=(20,))
    setup.runner().run([expected])
    assert (len(setup.chat.calls), len(setup.judge.calls)) == (answers, judgements + 2)

    reworded = Question("q1", "lookup", "Interest?", "20", sources=(PAGE,), answers=(20,))
    setup.runner().run([reworded])
    assert len(setup.chat.calls) == answers + 2


def test_an_answer_with_a_check_passed_over_is_not_saved(settings, tmp_path):
    small = FakeSmallChat(error=ProviderError("unreadable"))
    setup = Setup(settings, tmp_path, small=small)

    unfinished = setup.runner().run(ASKED[:1])

    assert "passed over" in unfinished[("agent", "q1")]
    assert ("agent", "q1") not in setup.store.load(ASKED)
    assert ("hybrid", "q1") in setup.store.load(ASKED)  # the plain path has no such checks


def test_a_check_passed_over_because_of_a_rate_limit_pauses_the_run(settings, tmp_path):
    small = FakeSmallChat(error=ProviderError(RATE_LIMITED))
    setup = Setup(settings, tmp_path, small=small)

    with pytest.raises(Paused):
        setup.runner().run(ASKED)


def test_a_run_with_reranking_skipped_saves_nothing_from_hybrid(settings, tmp_path):
    setup = Setup(settings, tmp_path, reranker=FakeReranker(error=ProviderError("down")))

    with pytest.raises(Paused, match="[Rr]erank"):  # failing again and again
        setup.runner().run(ASKED)

    assert setup.store.load(ASKED) == {}


def test_an_unreadable_judgement_leaves_the_answer_saved_to_judge_later(settings, tmp_path):
    setup = Setup(settings, tmp_path, judge=FakeChat("hmm"))

    unfinished = setup.runner().run(ASKED[:1])

    assert set(unfinished) == {("hybrid", "q1"), ("agent", "q1")}
    assert setup.store.load(ASKED)[("hybrid", "q1")]["judgement"] is None


def test_tokens_are_counted_for_each_answer_alone(settings, tmp_path):
    setup = Setup(settings, tmp_path)

    class Counting(FakeChat):
        def stream(self, messages):
            setup.meter.add("some-model", 100, 10)
            yield from super().stream(messages)

    setup.apps["hybrid"].state.answering = create_app(
        settings.model_copy(update={"agent": False}),
        parser=FakeParser(),
        providers=fake_providers(chat=Counting("It was 19.5 [1].")),
    ).state.answering

    setup.runner().run(ASKED)

    saved = setup.store.load(ASKED)
    assert saved[("hybrid", "q2")]["tokens"] == {"some-model": {"prompt": 100, "completion": 10}}
