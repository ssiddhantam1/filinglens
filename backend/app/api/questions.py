import json
import uuid
from collections.abc import Iterator
from typing import Annotated, Any

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, ConfigDict, StringConstraints
from sqlalchemy import select

from app.api.users import CurrentUser
from app.db.models import EvidenceRecord, Message

router = APIRouter()


class QuestionIn(BaseModel):
    question: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)
    ]
    conversation_id: uuid.UUID | None = None  # left out to start a new Conversation


class EvidenceOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    marker: int
    kind: str
    text: str
    location: dict[str, Any]
    figures: list[dict[str, str]]


class AnswerOut(BaseModel):
    id: uuid.UUID
    question: str
    content: str
    checks: dict[str, Any] | None
    evidence: list[EvidenceOut]


@router.post("/questions")
def ask(request: Request, user_id: CurrentUser, body: QuestionIn) -> StreamingResponse:
    """Streams server-sent events: step and generating, then done or error."""
    answering = request.app.state.answering
    conversation_id = body.conversation_id
    if conversation_id and not request.app.state.conversations.owns(user_id, conversation_id):
        raise HTTPException(404, "No such Conversation.")

    def stream() -> Iterator[str]:
        for event in answering.answer(body.question, user_id, conversation_id):
            yield f"event: {event.type}\ndata: {json.dumps(event.data)}\n\n"

    return StreamingResponse(
        stream(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.get("/answers/{answer_id}", response_model=AnswerOut)
def get_answer(request: Request, user_id: CurrentUser, answer_id: uuid.UUID) -> AnswerOut:
    with request.app.state.sessions() as session:
        answer = session.get(Message, answer_id)
        if answer is None or answer.user_id != user_id or answer.question is None:
            raise HTTPException(404, "No such Answer.")
        evidence = session.scalars(
            select(EvidenceRecord)
            .where(EvidenceRecord.message_id == answer_id)
            .order_by(EvidenceRecord.marker)
        )
        return AnswerOut(
            id=answer.id,
            question=answer.question.content,
            content=answer.content,
            checks=answer.checks,
            evidence=[EvidenceOut.model_validate(item) for item in evidence],
        )
