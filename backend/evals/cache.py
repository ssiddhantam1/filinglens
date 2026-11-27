"""The results of one configuration, a file per Question and mode, so a stopped run carries on."""

import hashlib
import json
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from evals import judge
from evals.questions import Question

Key = tuple[str, str]  # mode, question id


def digest(*parts: object) -> str:
    return hashlib.sha256(json.dumps(parts, sort_keys=True).encode()).hexdigest()[:12]


class RunStore:
    def __init__(self, folder: Path, judge_model: str = "") -> None:
        self.folder, self._judge_model = folder, judge_model

    def save(self, question: Question, record: Mapping[str, Any]) -> None:
        """Replaces what is saved, in one step so that a stop cannot leave half a file."""
        marked = {**record, "question_key": self._asked(question)}
        if marked.get("judgement"):
            marked["judgement_key"] = self._expected(question)
        path = self.folder / record["mode"] / f"{question.id}.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_suffix(".tmp")
        temporary.write_text(json.dumps(marked, indent=1))
        temporary.replace(path)

    def load(self, questions: Sequence[Question]) -> dict[Key, dict[str, Any]]:
        """What still holds: an Answer to the same words, a judgement of the same expectation."""
        found: dict[Key, dict[str, Any]] = {}
        for question in questions:
            for path in sorted(self.folder.glob(f"*/{question.id}.json")):
                record = json.loads(path.read_text())
                if record["question_key"] != self._asked(question):
                    continue
                if record.get("judgement_key") != self._expected(question):
                    record["judgement"] = None
                found[(record["mode"], question.id)] = record
        return found

    def _asked(self, question: Question) -> str:
        return digest(question.question)

    def _expected(self, question: Question) -> str:
        return digest(question.question, question.expected, judge.VERSION, self._judge_model)
