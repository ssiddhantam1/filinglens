"""How one Answer is scored, and how scores are added up."""

import pytest

from evals.questions import Question, SecRow
from evals.scoring import figure_rates, matches_exactly, retrieval_hit, scores


def question(type="calculation", **fields):
    return Question("q", type, "What was it?", "x", **fields)


def filing(name):
    return {"kind": "passage", "text": "t", "location": {"filing_name": name}, "figures": []}


def row(value):
    return {
        "kind": "query_row",
        "text": "t",
        "location": {"dataset": "SEC"},
        "figures": [{"column": "value", "value": value, "unit": "USD"}],
    }


@pytest.mark.parametrize(
    ("answer", "matches"),
    [
        ("It was $19.5 million [1].", True),
        ("About 19.45 million.", True),
        ("It was 21 million [19].", False),  # a citation marker is not a figure
        ("I don't know.", False),
    ],
)
def test_a_number_matches_within_rounding(answer, matches):
    assert matches_exactly(question(answers=(19.5,)), answer) is matches


def test_a_looked_up_figure_must_be_that_figure():
    employees = question("lookup", answers=(14669,))

    assert matches_exactly(employees, "14,669 people [1].")
    assert not matches_exactly(employees, "14,773 people [1].")  # another year, 0.7% away


def test_commas_signs_and_accounting_negatives_are_read():
    assert matches_exactly(question(answers=(4781374,)), "They total $4,781,374 thousand.")
    assert matches_exactly(question(answers=(-7.44,)), "A change of (7.4)%.")
    assert matches_exactly(question(answers=(-7.44,)), "A change of −7.4%.")


def test_a_figure_repeated_from_the_question_does_not_count():
    asked = Question(
        "q", "calculation", "What share of the $39 million rise?", "x", answers=(39.2,)
    )

    assert not matches_exactly(asked, "The rise was $39 million.")


def test_a_named_answer_must_name_it():
    who = question("current", phrases=("Lip-Bu Tan",))

    assert matches_exactly(who, "It is lip-bu tan [1].")
    assert not matches_exactly(who, "It is Pat Gelsinger [1].")


def test_an_unanswerable_question_has_no_exact_match():
    assert matches_exactly(question("unanswerable"), "I don't know.") is None


def test_retrieval_hits_when_every_expected_page_is_among_the_evidence():
    two = question("multi_step", sources=("dev/pdf/ETR/2008/page_1.pdf", "a/ETR/2011/page_2.pdf"))

    assert retrieval_hit(two, [filing("ETR-2008-page_1.pdf")]) is False
    assert retrieval_hit(two, [filing("ETR-2008-page_1.pdf"), filing("ETR-2011-page_2.pdf")])


def test_retrieval_hits_when_every_expected_sec_figure_is_among_the_rows():
    two = question(
        "sec_data",
        sec_rows=(SecRow("A", "Assets", "2016-12-31", 83402000000),
                  SecRow("A", "Assets", "2017-12-31", 131310000000)),
    )  # fmt: skip

    assert retrieval_hit(two, [row("83,402,000,000")]) is False
    assert retrieval_hit(two, [row("83,402,000,000"), row("131,310,000,000")])
    assert retrieval_hit(two, [filing("ETR-2008-page_1.pdf")]) is False


def test_a_current_fact_is_found_when_web_evidence_names_it():
    who = question("current", phrases=("Ternus",))
    web = {"kind": "web", "text": "John Ternus leads", "location": {"url": "u"}, "figures": []}

    assert retrieval_hit(who, [web])
    assert retrieval_hit(who, [filing("x.pdf")]) is False
    assert retrieval_hit(question("unanswerable"), [web]) is None


def judged(correct, *claims):
    return {
        "correct": correct,
        "claims": [{"claim": "c", "cites": c, "supported_by": s} for c, s in claims],
    }


def record(**fields):
    base: dict = {"answer": "It was 19.5 [1].", "evidence": [], "figures": [], "judgement": None}
    return {**base, **fields}


def test_correct_needs_both_the_judge_and_the_number():
    asked = question(answers=(19.5,))

    assert scores(asked, record(judgement=judged(True))).correct is True
    assert scores(asked, record(judgement=judged(False))).correct is False
    assert scores(asked, record(answer="Nine.", judgement=judged(True))).correct is False
    assert scores(asked, record()).correct is None  # not yet judged


def test_the_judge_alone_scores_an_unanswerable_question():
    assert scores(question("unanswerable"), record(judgement=judged(True))).correct is True


def test_faithfulness_and_citation_accuracy_are_shares_of_claims():
    judgement = judged(True, ([1], [1]), ([2], [1]), ([], [1]), ([3], []))

    found = scores(question(answers=(19.5,)), record(judgement=judgement))

    assert found.faithfulness == 0.75  # three claims have support
    assert found.citation_accuracy == 0.25  # one cites what supports it


def test_an_answer_with_no_claims_has_no_faithfulness():
    found = scores(question("unanswerable"), record(judgement=judged(True)))

    assert (found.faithfulness, found.citation_accuracy) == (None, None)


def test_the_number_check_rate_counts_verified_and_calculated_figures():
    figures = [{"status": s} for s in ("verified", "calculated", "web", "unverified")]

    assert figure_rates(figures) == (0.25, 0.5)  # verified, verified or calculated
    assert figure_rates([]) == (None, None)


@pytest.mark.parametrize(
    "answer",
    ["It is Lip‑Bu Tan [1].", "It is Lip‐Bu Tan.", "It is Lip–Bu Tan."],
)
def test_a_name_written_with_typographic_hyphens_and_spaces_still_matches(answer):
    assert matches_exactly(question("current", phrases=("Lip-Bu Tan",)), answer)
