"""Scores one saved Answer. Pure: no model is called here."""

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from evals.questions import Question

ROUNDING = 0.01  # a worked-out figure may be rounded to one decimal place
STATED = 0.001  # a looked-up figure must be that figure, not a neighbouring one


@dataclass(frozen=True)
class Scores:
    hit: bool | None
    exact: bool | None  # the Answer states the number or name expected
    judged: bool | None
    correct: bool | None
    faithfulness: float | None  # share of claims some Evidence supports
    citation_accuracy: float | None  # share of claims that cite Evidence supporting them
    verified: float | None  # share of figures the Number check verified
    confirmed: float | None  # verified or calculated


def filing_name(source: str) -> str:
    return "-".join(Path(source).parts[-3:])  # ETR-2008-page_1.pdf


def numbers(text: str) -> list[float]:
    text = text.replace("−", "-").replace(",", "")
    text = re.sub(r"\(\$?(\d+(?:\.\d+)?)\)", r"-\1", text)  # (7.4) means -7.4
    return [float(n) for n in re.findall(r"-?\d+(?:\.\d+)?", text)]


def _plain(text: str) -> str:
    """Models write names with typographic hyphens and unbreakable spaces."""
    text = re.sub(r"[\u2010-\u2015\u2212]", "-", text)
    return " ".join(text.split()).lower()


def matches_exactly(question: Question, answer: str) -> bool | None:
    """Whether the Answer states an accepted value the Question did not give, or the name."""
    if question.phrases:
        return any(_plain(phrase) in _plain(answer) for phrase in question.phrases)
    if not question.answers:
        return None
    tolerance = STATED if question.type == "lookup" else ROUNDING
    given = set(numbers(question.question))
    stated = [n for n in numbers(re.sub(r"\[\d+\]", " ", answer)) if n not in given]
    return any(abs(n - a) <= tolerance * abs(a) for n in stated for a in question.answers)


def retrieval_hit(question: Question, evidence: Sequence[Mapping[str, Any]]) -> bool | None:
    """Whether the Evidence given to the model holds everything the answer rests on."""
    if question.sources:
        held = {item["location"].get("filing_name") for item in evidence}
        return all(filing_name(source) in held for source in question.sources)
    if question.sec_rows:
        stated = {
            value
            for item in evidence
            if item["kind"] == "query_row"
            for figure in item["figures"]
            for value in numbers(figure["value"])
        }
        return all(float(row.value) in stated for row in question.sec_rows)
    if question.phrases:
        return any(
            item["kind"] == "web" and matches_exactly(question, item["text"]) for item in evidence
        )
    return None


def figure_rates(figures: Sequence[Mapping[str, Any]]) -> tuple[float | None, float | None]:
    if not figures:
        return None, None
    statuses = [figure["status"] for figure in figures]
    verified = statuses.count("verified")
    return verified / len(statuses), (verified + statuses.count("calculated")) / len(statuses)


def scores(question: Question, record: Mapping[str, Any]) -> Scores:
    exact = matches_exactly(question, record["answer"])
    judgement = record.get("judgement")
    judged = judgement["correct"] if judgement else None
    claims = judgement["claims"] if judgement else []
    verified, confirmed = figure_rates(record["figures"])
    return Scores(
        hit=retrieval_hit(question, record["evidence"]),
        exact=exact,
        judged=judged,
        correct=None if judged is None else judged and exact is not False,
        faithfulness=_share([bool(c["supported_by"]) for c in claims]),
        citation_accuracy=_share([bool(set(c["cites"]) & set(c["supported_by"])) for c in claims]),
        verified=verified,
        confirmed=confirmed,
    )


def _share(marks: Sequence[bool]) -> float | None:
    return sum(marks) / len(marks) if marks else None
