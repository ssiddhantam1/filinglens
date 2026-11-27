"""The Eval questions: one file, each with its expected answer and where it comes from."""

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

QUESTIONS = Path(__file__).parent / "questions.jsonl"
TYPES = ("lookup", "calculation", "multi_step", "sec_data", "current", "unanswerable")


@dataclass(frozen=True)
class SecRow:
    company: str
    tag: str
    period_end: str
    value: float


@dataclass(frozen=True)
class Question:
    id: str
    type: str
    question: str
    expected: str  # in words, for the judge and the reader
    sources: tuple[str, ...] = ()  # the corpus pages that answer it
    sec_rows: tuple[SecRow, ...] = ()  # the SEC figures that answer it
    answers: tuple[float, ...] = ()  # every accepted way of writing the number
    phrases: tuple[str, ...] = ()  # any one of these names the answer
    as_of: str = ""  # when a current fact was last confirmed


def load(path: Path = QUESTIONS) -> list[Question]:
    questions = [_question(json.loads(line)) for line in path.read_text().splitlines() if line]
    ids = [q.id for q in questions]
    if repeated := sorted({i for i in ids if ids.count(i) > 1}):
        raise ValueError(f"Repeated question ids: {', '.join(repeated)}")
    return questions


def _question(fields: dict[str, Any]) -> Question:
    if fields.get("type") not in TYPES:
        raise ValueError(f"Question {fields.get('id')} has an unknown type.")
    values: dict[str, Any] = {
        key: tuple(value) if isinstance(value, list) else value for key, value in fields.items()
    }
    values["sec_rows"] = tuple(SecRow(**row) for row in values.get("sec_rows", ()))
    return Question(**values)
