import uuid
from datetime import date, datetime
from typing import Any

from sqlalchemy import DateTime, Float, ForeignKey, UniqueConstraint, false, func
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

# Owns what was stored before accounts existed, and what the Eval script stores (ADR 0005).
DEFAULT_USER_ID = uuid.UUID("00000000-0000-0000-0000-000000000001")


class Base(DeclarativeBase):
    pass


class User(Base):
    __tablename__ = "users"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    # Both are empty only for the default user, until the first account takes it over.
    email: Mapped[str | None] = mapped_column(unique=True)
    password_hash: Mapped[str | None]
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


def _id() -> Mapped[uuid.UUID]:
    return mapped_column(primary_key=True, default=uuid.uuid4)


def _user_id() -> Mapped[uuid.UUID]:
    return mapped_column(ForeignKey("users.id"), default=DEFAULT_USER_ID, index=True)


def _created_at() -> Mapped[datetime]:
    # clock_timestamp, so rows written in one transaction still have an order
    return mapped_column(DateTime(timezone=True), server_default=func.clock_timestamp())


class Filing(Base):
    __tablename__ = "filings"
    __table_args__ = (UniqueConstraint("user_id", "sha256"),)

    id: Mapped[uuid.UUID] = _id()
    user_id: Mapped[uuid.UUID] = _user_id()
    name: Mapped[str]
    sha256: Mapped[str]
    path: Mapped[str]
    created_at: Mapped[datetime] = _created_at()
    jobs: Mapped[list["IngestionJob"]] = relationship(
        back_populates="filing", order_by="IngestionJob.created_at"
    )

    @property
    def latest_job(self) -> "IngestionJob":
        return self.jobs[-1]


class IngestionJob(Base):
    __tablename__ = "ingestion_jobs"

    id: Mapped[uuid.UUID] = _id()
    user_id: Mapped[uuid.UUID] = _user_id()
    filing_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("filings.id", ondelete="CASCADE"), index=True
    )
    status: Mapped[str]  # queued, running, done or failed
    error: Mapped[str | None]
    created_at: Mapped[datetime] = _created_at()
    filing: Mapped[Filing] = relationship(back_populates="jobs")


class ChunkRecord(Base):
    """A stored Chunk. Postgres is the source of truth for it (ADR 0002)."""

    __tablename__ = "chunks"

    id: Mapped[uuid.UUID] = _id()
    user_id: Mapped[uuid.UUID] = _user_id()
    filing_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("filings.id", ondelete="CASCADE"), index=True
    )
    position: Mapped[int]
    kind: Mapped[str]  # text or table
    text: Mapped[str]
    page: Mapped[int]
    bbox: Mapped[list[float]] = mapped_column(ARRAY(Float))
    table_data: Mapped[dict[str, Any] | None] = mapped_column(JSONB(none_as_null=True))
    indexed: Mapped[bool] = mapped_column(default=False, server_default=false())
    filing: Mapped[Filing] = relationship()


class ProviderUsage(Base):
    __tablename__ = "provider_usage"

    provider: Mapped[str] = mapped_column(primary_key=True)
    day: Mapped[date] = mapped_column(primary_key=True)
    used: Mapped[float]


class Conversation(Base):
    __tablename__ = "conversations"

    id: Mapped[uuid.UUID] = _id()
    user_id: Mapped[uuid.UUID] = _user_id()
    title: Mapped[str]
    created_at: Mapped[datetime] = _created_at()
    updated_at: Mapped[datetime] = _created_at()  # when it last gained an Answer


class Message(Base):
    __tablename__ = "messages"

    id: Mapped[uuid.UUID] = _id()
    user_id: Mapped[uuid.UUID] = _user_id()
    conversation_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("conversations.id", ondelete="CASCADE"), index=True
    )
    role: Mapped[str]  # question or answer
    content: Mapped[str]
    question_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("messages.id"))
    # For an Answer: what the Number check and verification found.
    checks: Mapped[dict[str, Any] | None] = mapped_column(JSONB(none_as_null=True))
    created_at: Mapped[datetime] = _created_at()
    conversation: Mapped[Conversation] = relationship()
    question: Mapped["Message | None"] = relationship(remote_side=[id])


class EvidenceRecord(Base):
    """Evidence given to the model for an Answer, copied so it outlives its source (ADR 0001)."""

    __tablename__ = "evidence"
    __table_args__ = (UniqueConstraint("message_id", "marker"),)

    id: Mapped[uuid.UUID] = _id()
    user_id: Mapped[uuid.UUID] = _user_id()
    message_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("messages.id", ondelete="CASCADE"))
    marker: Mapped[int]
    kind: Mapped[str]
    text: Mapped[str]
    location: Mapped[dict[str, Any]] = mapped_column(JSONB)
    figures: Mapped[list[dict[str, str]]] = mapped_column(JSONB)
    message: Mapped[Message] = relationship()


class Trace(Base):
    """One run of a Question: what each step was given and made, kept for a while."""

    __tablename__ = "traces"

    id: Mapped[str] = mapped_column(primary_key=True)  # the trace id its steps share
    user_id: Mapped[uuid.UUID] = _user_id()
    answer_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("messages.id", ondelete="CASCADE"), index=True
    )  # none when the Question was not answered
    conversation_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("conversations.id", ondelete="CASCADE"), index=True
    )
    question: Mapped[str]
    error: Mapped[str | None]
    created_at: Mapped[datetime] = _created_at()


class TraceStep(Base):
    """One step of a trace: its time, model call and outcome."""

    __tablename__ = "trace_steps"
    __table_args__ = (UniqueConstraint("trace_id", "position"),)

    id: Mapped[uuid.UUID] = _id()
    trace_id: Mapped[str] = mapped_column(ForeignKey("traces.id", ondelete="CASCADE"))
    position: Mapped[int]  # in the order the steps began
    span_id: Mapped[str]
    parent_id: Mapped[str | None]
    name: Mapped[str]
    kind: Mapped[str]
    started_ms: Mapped[float]  # after the run began
    ms: Mapped[float]
    model: Mapped[str | None]
    prompt_tokens: Mapped[int | None]
    completion_tokens: Mapped[int | None]
    evidence: Mapped[int | None]  # how many pieces the step found
    detail: Mapped[str | None]  # such as the query it ran
    input: Mapped[Any] = mapped_column(JSONB(none_as_null=True))
    output: Mapped[Any] = mapped_column(JSONB(none_as_null=True))
    error: Mapped[str | None]
    trace: Mapped[Trace] = relationship()


class CachedEmbedding(Base):
    __tablename__ = "embedding_cache"

    key: Mapped[str] = mapped_column(primary_key=True)  # a hash of the model and the text
    model: Mapped[str]
    vector: Mapped[list[float]] = mapped_column(ARRAY(Float))
    created_at: Mapped[datetime] = _created_at()


class CachedAnswer(Base):
    __tablename__ = "answer_cache"

    key: Mapped[str] = mapped_column(primary_key=True)  # see answering/cache.py
    user_id: Mapped[uuid.UUID] = _user_id()
    version: Mapped[str]  # of the code and prompts that made it
    answer: Mapped[dict[str, Any]] = mapped_column(JSONB)
    created_at: Mapped[datetime] = _created_at()


class CachedReply(Base):
    """A model's reply, reused by Eval runs only."""

    __tablename__ = "model_cache"

    key: Mapped[str] = mapped_column(primary_key=True)
    reply: Mapped[str]
    usage: Mapped[list[list[Any]]] = mapped_column(JSONB)  # model, prompt and reply tokens
    created_at: Mapped[datetime] = _created_at()
