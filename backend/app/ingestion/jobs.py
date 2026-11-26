"""Ingestion jobs: from a saved Filing to Chunks in Postgres (ADR 0003)."""

import logging
import uuid
from dataclasses import asdict
from pathlib import Path

from sqlalchemy import delete, update
from sqlalchemy.orm import Session, sessionmaker

from app.db.models import ChunkRecord, IngestionJob
from app.ingestion.chunking import chunk_blocks
from app.ingestion.parser import ParseError, Parser

log = logging.getLogger(__name__)


def run_ingestion(sessions: sessionmaker[Session], parser: Parser, job_id: uuid.UUID) -> None:
    with sessions.begin() as session:
        job = session.get_one(IngestionJob, job_id)
        job.status = "running"
        path, filing_id, user_id = job.filing.path, job.filing_id, job.filing.user_id

    try:
        chunks = chunk_blocks(parser.parse(Path(path)))
        if not chunks:
            raise ParseError("No readable text or tables were found.")
        with sessions.begin() as session:
            session.execute(delete(ChunkRecord).where(ChunkRecord.filing_id == filing_id))
            session.add_all(
                ChunkRecord(
                    user_id=user_id,
                    filing_id=filing_id,
                    position=position,
                    kind="table" if chunk.table else "text",
                    text=chunk.text,
                    page=chunk.page,
                    bbox=list(chunk.bbox),
                    table_data=asdict(chunk.table) if chunk.table else None,
                )
                for position, chunk in enumerate(chunks)
            )
            session.get_one(IngestionJob, job_id).status = "done"
    except ParseError as error:
        _fail(sessions, job_id, str(error))
    except Exception:
        log.exception("Ingestion job %s crashed", job_id)
        _fail(sessions, job_id, "Ingestion failed unexpectedly. See the server log.")


def fail_interrupted_jobs(sessions: sessionmaker[Session]) -> None:
    """Run at startup: unfinished jobs died with the previous process.

    Assumes a single server process.
    """
    with sessions.begin() as session:
        session.execute(
            update(IngestionJob)
            .where(IngestionJob.status.in_(["queued", "running"]))
            .values(status="failed", error="Interrupted by a server restart. Upload it again.")
        )


def _fail(sessions: sessionmaker[Session], job_id: uuid.UUID, reason: str) -> None:
    with sessions.begin() as session:
        job = session.get_one(IngestionJob, job_id)
        job.status, job.error = "failed", reason
