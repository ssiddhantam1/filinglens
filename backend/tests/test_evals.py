"""The Eval script, run here with fake Providers."""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import update

from app.db.models import IngestionJob
from app.ingestion.blocks import TextBlock
from app.main import create_app
from app.providers.base import ProviderError
from evals.run import (
    EvalQuestion,
    Result,
    evaluate,
    ingest,
    is_correct,
    load_results,
    save_results,
)
from tests.fakes import FakeChat, FakeParser, FakeReranker, FakeSmallChat, fake_providers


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
        EvalQuestion("q1", "What was interest?", "dev/pdf/ETR/2008/page_1.pdf", [19.5]),
        EvalQuestion("q2", "What was revenue?", "dev/pdf/ETR/2008/page_2.pdf", [7.0]),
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
        evaluate(app, [EvalQuestion("q1", "Net sales?", "x", [1.0])], answer=False)


def loaded(app, tmp_path):
    page = tmp_path / "page_1.pdf"
    page.write_bytes(b"%PDF-1.7 one")
    ingest(app, {"dev/pdf/ETR/2008/page_1.pdf": page})
    return app


def test_an_answer_with_a_check_passed_over_is_not_counted(settings, tmp_path):
    small = FakeSmallChat(error=ProviderError("rate limited"))
    app = create_app(settings, parser=FakeParser(), providers=fake_providers(small_chat=small))

    with pytest.raises(ProviderError, match="passed over"):
        evaluate(loaded(app, tmp_path), [EvalQuestion("q1", "Net sales?", "", [1.0])])


def test_a_question_no_filing_answers_has_no_hit_rate(settings, tmp_path):
    app = create_app(settings, parser=FakeParser(), providers=fake_providers())

    report = evaluate(loaded(app, tmp_path), [EvalQuestion("q1", "Net sales?", "", [1.0])])

    assert (report.hit_rate, report.correct_rate) == (None, 0.0)


def test_saved_results_can_be_read_back_to_resume_a_run(tmp_path):
    results = {"agent": [Result("q1", None, True, "5 [1].", ("table",), (), ({"text": "5"},))]}

    save_results(tmp_path / "run.json", results)

    assert load_results(tmp_path / "run.json") == results
    assert load_results(tmp_path / "missing.json") == {}


def test_a_figure_repeated_from_the_question_does_not_count():
    question = "What share of the $39 million rise came from transmission?"

    assert not is_correct("The rise was $39 million.", [39.2], question)
    assert is_correct("It was 15.6% of $39 million.", [15.6], question)


def test_a_page_left_half_loaded_by_a_stopped_run_is_loaded_again(settings, tmp_path):
    app = create_app(settings, parser=FakeParser(), providers=fake_providers())
    page = tmp_path / "page_1.pdf"
    page.write_bytes(b"%PDF-1.7 one")
    pages = {"dev/pdf/ETR/2008/page_1.pdf": page}
    ingest(app, pages)
    with app.state.sessions.begin() as session:
        session.execute(update(IngestionJob).values(status="running"))

    ingest(app, pages)

    assert TestClient(app).get("/filings").json()[0]["status"] == "done"
