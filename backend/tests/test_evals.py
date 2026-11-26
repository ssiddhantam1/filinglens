"""The Eval script, run here with fake Providers."""

import pytest

from app.ingestion.blocks import TextBlock
from app.main import create_app
from app.providers.base import ProviderError
from evals.run import Question, evaluate, ingest, is_correct
from tests.fakes import FakeChat, FakeParser, FakeReranker, fake_providers


@pytest.mark.parametrize(
    ("answer", "correct"),
    [
        ("It was $19.5 million [1].", True),
        ("About 19.45 million.", True),
        ("It was 21 million [19].", False),  # a citation marker is not a figure
        ("I don't know.", False),
    ],
)
def test_an_answer_is_correct_when_it_states_an_accepted_value(answer, correct):
    assert is_correct(answer, [19.5]) is correct


def test_commas_signs_and_accounting_negatives_are_read():
    assert is_correct("They total $4,781,374 thousand.", [4781374])
    assert is_correct("A change of (7.4)%.", [-7.44])
    assert is_correct("A change of −7.4%.", [-7.44])


def test_reports_hit_rate_and_correctness(settings, tmp_path):
    chat = FakeChat("It was 19.5 [1].")
    app = create_app(
        settings,
        parser=FakeParser([TextBlock("Interest was 19.5.", 1, (0, 0, 1, 1))]),
        providers=fake_providers(chat=chat),
    )
    page = tmp_path / "page_1.pdf"
    page.write_bytes(b"%PDF-1.7 one")
    ingest(app, {"dev/pdf/ETR/2008/page_1.pdf": page})
    ingest(app, {"dev/pdf/ETR/2008/page_1.pdf": page})  # a second run skips what is loaded
    questions = [
        Question("q1", "What was interest?", "dev/pdf/ETR/2008/page_1.pdf", [19.5]),
        Question("q2", "What was revenue?", "dev/pdf/ETR/2008/page_2.pdf", [7.0]),
    ]

    report = evaluate(app, questions)

    assert (report.hit_rate, report.correct_rate) == (0.5, 0.5)


def test_a_run_with_reranking_skipped_is_refused(settings, tmp_path):
    app = create_app(
        settings,
        parser=FakeParser(),
        providers=fake_providers(reranker=FakeReranker(error=ProviderError("down"))),
    )
    page = tmp_path / "page_1.pdf"
    page.write_bytes(b"%PDF-1.7 one")
    ingest(app, {"dev/pdf/ETR/2008/page_1.pdf": page})

    with pytest.raises(ProviderError, match="[Rr]erank"):
        evaluate(app, [Question("q1", "Net sales?", "x", [1.0])], answer=False)
