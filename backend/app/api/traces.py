from datetime import datetime
from typing import Any

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field

from app.answering.traces import Summary
from app.api.users import CurrentUser

router = APIRouter(prefix="/traces")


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
    input: Any
    output: Any
    error: str | None


class TraceOut(BaseModel):
    trace_id: str
    question: str
    asked_at: datetime
    error: str | None
    steps: list[StepOut]


@router.get("")
def list_traces(request: Request, user_id: CurrentUser) -> list[Summary]:
    """The latest traced Questions, newest first."""
    return request.app.state.traces.recent(user_id)


@router.get("/{trace_id}")
def read_trace(request: Request, user_id: CurrentUser, trace_id: str) -> TraceOut:
    found = request.app.state.traces.read(user_id, trace_id)
    if found is None:
        raise HTTPException(404, "No such trace. Traces are removed after a while.")
    trace, steps = found
    return TraceOut(
        trace_id=trace.id,
        question=trace.question,
        asked_at=trace.created_at,
        error=trace.error,
        steps=[StepOut.model_validate(step) for step in steps],
    )
