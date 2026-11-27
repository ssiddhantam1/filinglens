"""The saved traces: one for each Question run, whether or not it ended in an Answer."""

import logging
import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session, sessionmaker

from app import tracing
from app.db.models import Conversation, Trace, TraceStep

RECENT = 50

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class Summary:
    trace_id: str
    answer_id: uuid.UUID | None  # None when the Question was not answered
    question: str
    asked_at: datetime
    error: str | None
    ms: float
    tokens: int
    errors: int  # steps that failed, including any that were passed over


class Traces:
    """Every read takes the user, so another analyst's trace is never reachable."""

    def __init__(self, sessions: sessionmaker[Session], retention_days: int) -> None:
        self._sessions, self._days = sessions, retention_days

    def save(
        self,
        collected: tracing.Collected,
        user_id: uuid.UUID,
        question: str,
        answer_id: uuid.UUID | None = None,
        conversation_id: uuid.UUID | None = None,
        error: str | None = None,
    ) -> str | None:
        """The trace's id once saved. A trace that cannot be saved never loses an Answer."""
        if not collected.steps:
            return None
        try:
            with self._sessions.begin() as session:
                if conversation_id and not session.get(Conversation, conversation_id):
                    conversation_id = None  # deleted while the Question ran
                trace = Trace(
                    id=collected.trace_id,
                    user_id=user_id,
                    answer_id=answer_id,
                    conversation_id=conversation_id,
                    question=tracing.redacted(question),
                    error=error and tracing.redacted(error),
                )
                session.add(trace)
                session.add_all(
                    TraceStep(trace=trace, position=position, **step)
                    for position, step in enumerate(collected.steps)
                )
            self.prune()
        except Exception:
            log.exception("Could not save a trace")
            return None
        return collected.trace_id

    def prune(self) -> None:
        """Removes traces older than the retention, whoever's they are."""
        with self._sessions.begin() as session:
            oldest = func.now() - timedelta(days=self._days)
            session.execute(delete(Trace).where(Trace.created_at < oldest))

    def recent(self, user_id: uuid.UUID) -> list[Summary]:
        spent = func.coalesce(TraceStep.prompt_tokens, 0) + func.coalesce(
            TraceStep.completion_tokens, 0
        )
        query = (
            select(
                Trace.id.label("trace_id"),
                Trace.answer_id,
                Trace.question,
                Trace.created_at.label("asked_at"),
                Trace.error,
                func.max(TraceStep.started_ms + TraceStep.ms).label("ms"),
                func.sum(spent).label("tokens"),
                func.count(TraceStep.error).label("errors"),
            )
            .join(TraceStep, TraceStep.trace_id == Trace.id)
            .where(Trace.user_id == user_id)
            .group_by(Trace.id)
            .order_by(Trace.created_at.desc())
            .limit(RECENT)
        )
        with self._sessions() as session:
            return [Summary(**row._asdict()) for row in session.execute(query)]

    def read(self, user_id: uuid.UUID, trace_id: str) -> tuple[Trace, Sequence[Any]] | None:
        with self._sessions() as session:
            trace = session.get(Trace, trace_id)
            if trace is None or trace.user_id != user_id:
                return None
            steps = session.scalars(
                select(TraceStep).where(TraceStep.trace_id == trace_id).order_by(TraceStep.position)
            ).all()
            return trace, steps
