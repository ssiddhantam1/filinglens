import uuid

import pytest

from app.evidence import Evidence, Figure, FilingLocation, QueryLocation, WebLocation
from app.number_check import check_figures

FILED = FilingLocation(uuid.uuid4(), "acme.pdf", 9, (0, 0, 1, 1))


def row(value: str, unit: str = "millions", text: str = "") -> Evidence:
    return Evidence(
        "table_row",
        text or f"Net sales | 2019: {value}",
        FILED,
        figures=(Figure("2019", value, unit),),
    )


def passage(text: str) -> Evidence:
    return Evidence("passage", text, FILED)


def web(text: str) -> Evidence:
    return Evidence("web", text, WebLocation("https://example.com/a", "News"))


def queried(value: str, unit: str) -> Evidence:
    return Evidence(
        "query_row",
        f"value: {value}",
        QueryLocation("SEC", "SELECT 1", 1),
        figures=(Figure("value", value, unit),),
    )


def statuses(answer: str, *evidence: Evidence, question: str = "") -> list[tuple[str, str]]:
    return [(f.text, f.status) for f in check_figures(answer, evidence, question)]


@pytest.mark.parametrize(
    ("written", "source"),
    [
        ("1,450", row("1,450")),
        ("$1,450 million", row("1,450")),
        ("$1.45 billion", row("1,450")),
        ("$1.5 billion", row("1,450")),  # within half of the last shown digit
        ("965.6 million", row("965,635", "thousands")),
        ("965,635,000", row("965,635", "thousands")),
        ("1,450", row("1,450", "")),
        ("5.9%", row("5.9%", "%")),
        ("6 percent", row("5.9%", "%")),
        ("$39 million", passage("Net revenue increased $39 million.")),
        ("$13.54 billion", queried("13535000000", "USD")),
        ("6.11%", queried("0.061098", "")),
    ],
)
def test_a_figure_matching_its_cited_evidence_is_verified(written, source):
    assert statuses(f"Sales were {written} [1].", source) == [(written, "verified")]


@pytest.mark.parametrize(
    ("written", "source"),
    [
        ("1,451", row("1,450")),
        ("$1.6 billion", row("1,450")),
        ("$1,450 billion", row("1,450")),
        ("5.9%", row("5.9", "millions")),
        ("5.9", row("5.9%", "%")),
        ("$13,535", queried("13535000000", "USD")),
    ],
)
def test_a_figure_that_differs_from_its_cited_evidence_is_unverified(written, source):
    assert statuses(f"Sales were {written} [1].", source) == [(written, "unverified")]


def test_parentheses_mean_negative():
    loss = row("(7.4)")

    assert statuses("The change was -7.4 [1].", loss) == [("-7.4", "verified")]
    assert statuses("The change was (7.4) [1].", loss) == [("(7.4)", "verified")]
    assert statuses("Revenue fell by 7.4 [1].", loss) == [("7.4", "verified")]
    assert statuses("Revenue was 7.4 [1].", loss) == [("7.4", "unverified")]
    assert statuses("The change was -7.4 [1].", row("7.4")) == [("-7.4", "unverified")]


def test_only_the_cited_evidence_counts():
    answer = "Hardware was 1,450 [2]. Software was 900 [1]."

    assert statuses(answer, row("1,450"), row("900")) == [
        ("1,450", "unverified"),
        ("900", "unverified"),
    ]


def test_a_figure_without_its_own_marker_uses_the_markers_nearby():
    answer = "Sales in the U.S. were 1,450. They rose [1].\n\nIn short: 1,450."

    assert [status for _, status in statuses(answer, row("1,450"))] == ["verified", "verified"]


def test_an_answer_that_cites_nothing_verifies_nothing():
    assert statuses("Sales were 1,450.", row("1,450")) == [("1,450", "unverified")]


def test_years_dates_markers_and_durations_are_not_figures():
    answer = (
        "1. As of December 31, 2003, the 10-K for FY2003 (page 84, Note 5) shows debt due "
        "in the next 24 months and over 2018-2022 in Q4 [1]."
    )

    assert statuses(answer, row("965")) == []


def test_web_evidence_never_verifies_a_figure():
    assert statuses("Sales were $2 billion [1].", web("Sales hit $2 billion.")) == [
        ("$2 billion", "web")
    ]
    both = "Sales were 1,450 [1][2]."
    assert statuses(both, web("Sales hit 1,450."), row("1,450")) == [("1,450", "verified")]


def test_a_figure_the_question_gave_is_not_flagged():
    question = "What share of the $39 million increase came from transmission?"
    answer = "Of the $39 million increase, 15.6% [1]."

    assert statuses(answer, row("6.1"), question=question) == [("15.6%", "unverified")]


@pytest.mark.parametrize(
    ("answer", "source"),
    [
        ("$12 billion", passage("The company runs 12 plants.")),
        ("45%", passage("It has 45 stores.")),
        ("$300.7-million", passage("It has 300 employees.")),
        ("$1,234MM", passage("There was 1 item.")),
        ("3.5x", passage("There were 3 items.")),
        ("EUR5.2 billion", passage("It has 5 offices.")),
    ],
)
def test_a_number_that_only_looks_alike_does_not_verify(answer, source):
    [found] = check_figures(f"It was {answer} [1].", [source])

    assert (found.text, found.status) == (answer, "unverified")


@pytest.mark.parametrize(
    "answer",
    [
        "Net income was $300 million, down from last year [1].",
        "Downstream sales were $300 million [1].",
    ],
)
def test_a_loss_does_not_verify_a_gain_because_of_a_word_elsewhere(answer):
    assert statuses(answer, row("(300)")) == [("$300 million", "unverified")]


def test_a_passage_that_states_its_unit_applies_it():
    source = passage("(in millions) Cash 1,500")

    assert statuses("Cash was $1.5 billion [1].", source) == [("$1.5 billion", "verified")]


SALES = (row("1,666"), row("1,542"))


def test_differences_and_percentages_of_verified_figures_are_calculated():
    answer = (
        "Sales fell from $1,666 million [1] to $1,542 million [2], a change of "
        "$124 million, or 7.4 % [1][2].\n\n"
        "\\[ \\frac{-124\\text{ million}}{1,666\\text{ million}} \\times 100 "
        "\\approx -7.4\\% \\]"
    )

    assert statuses(answer, *SALES) == [
        ("$1,666 million", "verified"),
        ("$1,542 million", "verified"),
        ("$124 million", "calculated"),
        ("7.4 %", "calculated"),
        ("-124", "calculated"),
        ("1,666", "verified"),
        ("-7.4\\%", "calculated"),
    ]


@pytest.mark.parametrize("wrong", ["$130 million", "9.9%", "100"])
def test_a_figure_the_arithmetic_does_not_give_stays_unverified(wrong):
    answer = f"From $1,666 million [1] to $1,542 million [2], about {wrong} [1][2]."

    assert statuses(answer, *SALES)[-1] == (wrong, "unverified")


def test_nothing_is_calculated_from_unverified_figures():
    answer = "From $900 million [1] to $800 million [1], down $100 million [1]."

    assert {status for _, status in statuses(answer, row("5"))} == {"unverified"}


def rescaled(value: str, unit: str = "USD") -> Evidence:
    query = "SELECT company, unit, value / 1e6 AS value FROM facts"
    return Evidence(
        "query_row",
        f"unit: {unit} | value: {value}",
        QueryLocation("SEC", query, 1),
        figures=(Figure("value", value, unit),),
    )


@pytest.mark.parametrize("written", ["$30,101", "30,101 million", "$30.1 billion", "30,101"])
def test_nothing_is_verified_against_a_query_that_rescaled_its_amounts(written):
    assert statuses(f"Net income was {written} [1].", rescaled("30,101")) == [
        (written, "unverified")
    ]


def test_a_figure_from_a_rescaled_row_cannot_be_the_basis_of_a_calculation():
    answer = "It rose from $13,127 [1] to $30,101 [2], a difference of $16,974."

    found = statuses(answer, rescaled("13,127"), rescaled("30,101"))

    assert {status for _, status in found} == {"unverified"}


@pytest.mark.parametrize("written", ["30,101 million", "$30.1 billion"])
def test_a_scale_word_is_not_assumed_for_an_unlabelled_query_figure(written):
    assert statuses(f"It was {written} [1].", queried("30101", "")) == [(written, "unverified")]
