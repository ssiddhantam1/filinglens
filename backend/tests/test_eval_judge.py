"""The LLM judge, with a fake model."""

import pytest

from app.providers.base import ProviderError
from evals.judge import UnreadableJudgement, judge
from evals.questions import Question
from tests.fakes import FakeChat

ASKED = Question("q", "lookup", "What was interest?", "$19.5 million", answers=(19.5,))
EVIDENCE = [{"kind": "passage", "text": "Interest was 19.5.", "location": {}, "figures": []}]
REPLY = (
    '{"correct": true, "claims": [{"claim": "Interest was 19.5", "cites": [1], '
    '"supported_by": [1, 7]}], "reason": "matches"}'
)


def test_the_judge_sees_the_question_the_expected_answer_and_numbered_evidence():
    chat = FakeChat(REPLY)

    judge(chat, ASKED, "It was 19.5 [1].", EVIDENCE)

    shown = chat.calls[0][1]["content"]
    for part in ("What was interest?", "$19.5 million", "[1] Interest was 19.5.", "19.5 [1]."):
        assert part in shown


def test_markers_that_point_to_no_evidence_are_dropped():
    judgement = judge(FakeChat(REPLY), ASKED, "It was 19.5 [1].", EVIDENCE)

    assert judgement["correct"] is True
    assert judgement["claims"] == [
        {"claim": "Interest was 19.5", "cites": [1], "supported_by": [1]}
    ]


@pytest.mark.parametrize("reply", ["no idea", '{"correct": "yes", "claims": []}', '{"correct": 1}'])
def test_a_reply_that_is_not_a_judgement_is_an_error(reply):
    with pytest.raises(UnreadableJudgement):
        judge(FakeChat(reply), ASKED, "19.5", EVIDENCE)


def test_a_model_that_cannot_be_reached_is_passed_on():
    with pytest.raises(ProviderError, match="down"):
        judge(FakeChat("", error=ProviderError("down")), ASKED, "19.5", EVIDENCE)


def test_declining_is_wrong_when_an_answer_is_expected_whatever_the_judge_says():
    reply = '{"declined": true, "correct": true, "claims": []}'

    assert judge(FakeChat(reply), ASKED, "I don't know.", EVIDENCE)["correct"] is False


def test_declining_may_be_right_for_a_question_with_no_answer():
    unanswerable = Question("n", "unanswerable", "Revenue in 2031?", "No answer.")
    reply = '{"declined": true, "correct": true, "claims": []}'

    assert judge(FakeChat(reply), unanswerable, "I don't know.", EVIDENCE)["correct"] is True
