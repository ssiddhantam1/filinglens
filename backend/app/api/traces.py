import uuid
from datetime import datetime

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select
from sqlalchemy.orm import aliased

from app.api.users import CurrentUser
from app.db.models import Message, TraceStep

router = APIRouter(prefix="/traces")

RECENT = 50


class TraceSummary(BaseModel):
    answer_id: uuid.UUID
    conversation_id: uuid.UUID
    question: str
    asked_at: datetime
    ms: float
    tokens: int
    steps: int
    errors: int


class StepOut(BaseModel):
    model_config = ConfigDict(from_attributes=True, populate_by_name=True)

    id: str = Field(validation_alias="span_id")
    parent_id: str | None
    name: str
    kind: str
    started_ms: float
    ms: float
    model: str | None
    prompt_tokens: int | None
    completion_tokens: int | None
    evidence: int | None
    detail: str | None
    error: str | None


class TraceOut(BaseModel):
    answer_id: uuid.UUID
    question: str
    asked_at: datetime
    steps: list[StepOut]


@router.get("")
def list_traces(request: Request, user_id: CurrentUser) -> list[TraceSummary]:
    """The latest traced Answers, newest first."""
    question = aliased(Message)
    spent = func.coalesce(TraceStep.prompt_tokens, 0) + func.coalesce(
        TraceStep.completion_tokens, 0
    )
    query = (
        select(
            Message.id.label("answer_id"),
            Message.conversation_id,
            question.content.label("question"),
            Message.created_at.label("asked_at"),
            func.max(TraceStep.started_ms + TraceStep.ms).label("ms"),
            func.sum(spent).label("tokens"),
            func.count().label("steps"),
            func.count(TraceStep.error).label("errors"),
        )
        .join(TraceStep, TraceStep.message_id == Message.id)
        .join(question, question.id == Message.question_id)
        .where(Message.user_id == user_id)
        .group_by(Message.id, question.content)
        .order_by(Message.created_at.desc())
        .limit(RECENT)
    )
    with request.app.state.sessions() as session:
        return [TraceSummary.model_validate(row._asdict()) for row in session.execute(query)]


@router.get("/{answer_id}")
def read_trace(request: Request, user_id: CurrentUser, answer_id: uuid.UUID) -> TraceOut:
    with request.app.state.sessions() as session:
        answer = session.get(Message, answer_id)
        if answer is None or answer.user_id != user_id or answer.question is None:
            raise HTTPException(404, "No such trace.")
        steps = session.scalars(
            select(TraceStep).where(TraceStep.message_id == answer_id).order_by(TraceStep.position)
        ).all()
        if not steps:  # an Answer from before steps were kept
            raise HTTPException(404, "No trace was kept for this Answer.")
        return TraceOut(
            answer_id=answer.id,
            question=answer.question.content,
            asked_at=answer.created_at,
            steps=[StepOut.model_validate(step) for step in steps],
        )
