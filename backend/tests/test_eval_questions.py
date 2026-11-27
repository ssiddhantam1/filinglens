"""The Eval question file."""

import json
from collections import Counter
from pathlib import Path

import pytest

from evals.questions import QUESTIONS, TYPES, load

CORPUS = (QUESTIONS.parent / "corpus.txt").read_text().split()


def test_the_file_holds_thirty_questions_five_of_each_type():
    questions = load(QUESTIONS)

    assert Counter(q.type for q in questions) == {type_: 5 for type_ in TYPES}


def test_each_question_names_an_answer_and_where_it_comes_from():
    for q in load(QUESTIONS):
        assert q.expected
        if q.type in ("lookup", "calculation", "multi_step"):
            assert q.sources and q.answers
            assert set(q.sources) <= set(CORPUS)
        if q.type == "multi_step":
            assert len(q.sources) == 2
        if q.type == "sec_data":
            assert q.sec_rows and q.answers
        if q.type == "current":
            assert q.phrases and q.as_of
        if q.type == "unanswerable":
            assert not (q.sources or q.sec_rows or q.answers or q.phrases)


@pytest.mark.parametrize(
    "lines",
    [
        [{"id": "a", "type": "riddle", "question": "?", "expected": "x"}],
        [{"id": "a", "type": "unanswerable", "question": "?", "expected": "x"}] * 2,
    ],
)
def test_an_unknown_type_or_a_repeated_id_is_refused(tmp_path: Path, lines):
    path = tmp_path / "q.jsonl"
    path.write_text("".join(json.dumps(line) + "\n" for line in lines))

    with pytest.raises(ValueError):
        load(path)
