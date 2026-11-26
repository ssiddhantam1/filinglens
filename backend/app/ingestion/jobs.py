"""Ingestion jobs: from a saved Filing to Chunks in Postgres (ADR 0003)."""

import logging
import uuid
from dataclasses import asdict
from pathlib import Path

from sqlalchemy import select, update
from sqlalchemy.orm import Session, sessionmaker

from app.db.models import ChunkRecord, IngestionJob
from app.ingestion.chunking import chunk_blocks
from app.ingestion.parser import ParseError, Parser
from app.providers.base import Embedder, ProviderError
from app.retrieval.index import VectorIndex
from app.retrieval.indexing import index_pending_chunks

log = logging.getLogger(__name__)


def run_ingestion(
    sessions: sessionmaker[Session],
    parser: Parser,
    embedder: Embedder,
    index: VectorIndex,
    job_id: uuid.UUID,
) -> None:
    """Parses the Filing into Chunks, then indexes them.

    Chunks left by an earlier job are kept, so a retry only indexes what is missing.
    """
    with sessions.begin() as session:
        job = session.get_one(IngestionJob, job_id)
        job.status = "running"
        path, filing_id, user_id = job.filing.path, job.filing_id, job.filing.user_id
        parsed = session.scalar(
            select(ChunkRecord.id).where(ChunkRecord.filing_id == filing_id).limit(1)
        )

    try:
        if not parsed:
            _store_chunks(sessions, parser, Path(path), filing_id, user_id)
        index_pending_chunks(sessions, embedder, index, filing_id)
        with sessions.begin() as session:
            session.get_one(IngestionJob, job_id).status = "done"
    except (ParseError, ProviderError) as error:
        _fail(sessions, job_id, str(error))
    except Exception:
        log.exception("Ingestion job %s crashed", job_id)
        _fail(sessions, job_id, "Ingestion failed unexpectedly. See the server log.")


def _store_chunks(
    sessions: sessionmaker[Session],
    parser: Parser,
    path: Path,
    filing_id: uuid.UUID,
    user_id: uuid.UUID,
) -> None:
    chunks = chunk_blocks(parser.parse(path))
    if not chunks:
        raise ParseError("No readable text or tables were found.")
    with sessions.begin() as session:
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
