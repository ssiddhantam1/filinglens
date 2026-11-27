"""Conversations: the Questions and Answers an analyst keeps together."""

import uuid
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session, sessionmaker

from app.answering.citations import resolve_citations
from app.db.models import Conversation, EvidenceRecord, Message, Trace

TITLE_LENGTH = 80


@dataclass(frozen=True)
class Summary:
    id: uuid.UUID
    title: str
    updated_at: datetime


@dataclass(frozen=True)
class SavedAnswer:
    """An Answer as it was streamed: its text, the Evidence it cites and its checks."""

    id: uuid.UUID
    question: str
    content: str
    citations: list[dict[str, Any]]
    figures: list[dict[str, Any]]
    unsupported: list[str]
    uncited: bool
    skipped: list[str]
    trace_id: str | None = None  # of the run that made it, while that is kept


@dataclass(frozen=True)
class Transcript:
    id: uuid.UUID
    title: str
    answers: list[SavedAnswer]


def join_conversation(
    session: Session, conversation_id: uuid.UUID | None, user_id: uuid.UUID, question: str
) -> Conversation:
    """The analyst's Conversation to save an Answer in, marked as just used.

    A new one is started when none is named, or the named one was deleted meanwhile.
    """
    if conversation_id:
        found = session.get(Conversation, conversation_id, with_for_update=True)
        if found and found.user_id == user_id:
            found.updated_at = func.clock_timestamp()
            return found
    conversation = Conversation(user_id=user_id, title=_title(question))
    session.add(conversation)
    return conversation


def _title(question: str) -> str:
    if len(question) <= TITLE_LENGTH:
        return question
    return question[: TITLE_LENGTH - 1] + "…"


class Conversations:
    """Every method takes the user, so another analyst's Conversation is never reachable."""

    def __init__(self, sessions: sessionmaker[Session]) -> None:
        self._sessions = sessions

    def list_for(self, user_id: uuid.UUID) -> list[Summary]:
        query = (
            select(Conversation)
            .where(Conversation.user_id == user_id)
            .order_by(Conversation.updated_at.desc())
        )
        with self._sessions() as session:
            return [Summary(c.id, c.title, c.updated_at) for c in session.scalars(query)]

    def owns(self, user_id: uuid.UUID, conversation_id: uuid.UUID) -> bool:
        with self._sessions() as session:
            found = session.get(Conversation, conversation_id)
            return found is not None and found.user_id == user_id

    def read(self, user_id: uuid.UUID, conversation_id: uuid.UUID) -> Transcript | None:
        with self._sessions() as session:
            conversation = session.get(Conversation, conversation_id)
            if conversation is None or conversation.user_id != user_id:
                return None
            answers = session.scalars(
                select(Message)
                .where(Message.conversation_id == conversation_id, Message.role == "answer")
                .order_by(Message.created_at)
            ).all()
            evidence: dict[uuid.UUID, list[EvidenceRecord]] = {answer.id: [] for answer in answers}
            for record in session.scalars(
                select(EvidenceRecord)
                .where(EvidenceRecord.message_id.in_(evidence))
                .order_by(EvidenceRecord.marker)
            ):
                evidence[record.message_id].append(record)
            traced: dict[uuid.UUID | None, str] = {
                answer_id: trace_id
                for answer_id, trace_id in session.execute(
                    select(Trace.answer_id, Trace.id).where(Trace.answer_id.in_(evidence))
                )
            }
            return Transcript(
                conversation.id,
                conversation.title,
                [_saved(a, evidence[a.id], traced.get(a.id)) for a in answers],
            )

    def delete(self, user_id: uuid.UUID, conversation_id: uuid.UUID) -> bool:
        with self._sessions.begin() as session:
            deleted = session.scalar(
                delete(Conversation)
                .where(Conversation.id == conversation_id, Conversation.user_id == user_id)
                .returning(Conversation.id)
            )
        return deleted is not None


def _saved(answer: Message, evidence: list[EvidenceRecord], trace_id: str | None) -> SavedAnswer:
    assert answer.question is not None  # every Answer is saved with its Question
    cited = set(resolve_citations(answer.content, len(evidence))[1])
    checks = answer.checks or {}  # none were run on the earliest Answers
    return SavedAnswer(
        id=answer.id,
        question=answer.question.content,
        content=answer.content,
        citations=[
            {
                "marker": e.marker,
                "evidence": {
                    "kind": e.kind,
                    "text": e.text,
                    "location": e.location,
                    "figures": e.figures,
                },
            }
            for e in evidence
            if e.marker in cited
        ],
        figures=checks.get("figures", []),
        unsupported=checks.get("unsupported", []),
        uncited=checks.get("uncited", False),
        skipped=checks.get("skipped", []),
        trace_id=trace_id,
    )
