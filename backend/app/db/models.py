import uuid
from datetime import date, datetime
from typing import Any

from sqlalchemy import DateTime, Float, ForeignKey, UniqueConstraint, false, func
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

# Every record belongs to this user until authentication arrives (ADR 0005).
DEFAULT_USER_ID = uuid.UUID("00000000-0000-0000-0000-000000000001")


class Base(DeclarativeBase):
    pass


class User(Base):
    __tablename__ = "users"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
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
