import hashlib
import uuid
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, File, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, ConfigDict, computed_field
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.users import CurrentUser
from app.db.models import ChunkRecord, Filing, IngestionJob
from app.ingestion.chunking import estimate_tokens
from app.ingestion.jobs import run_ingestion

router = APIRouter()


class JobStarted(BaseModel):
    filing_id: uuid.UUID
    job_id: uuid.UUID
    status: str


class JobOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    filing_id: uuid.UUID
    status: str
    error: str | None


class FilingOut(BaseModel):
    id: uuid.UUID
    name: str
    status: str
    job_id: uuid.UUID
    created_at: datetime


class ChunkOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    kind: str
    text: str
    page: int
    bbox: list[float]

    @computed_field  # type: ignore[prop-decorator]
    @property
    def tokens(self) -> int:
        """An estimate, the same one that decided where this Chunk ends."""
        return estimate_tokens(self.text)


@router.post("/filings", status_code=202, response_model=JobStarted)
def upload_filing(
    request: Request,
    background: BackgroundTasks,
    user_id: CurrentUser,
    file: Annotated[UploadFile, File()],
) -> JobStarted:
    settings, sessions = request.app.state.settings, request.app.state.sessions
    limit = settings.max_upload_mb * 1024 * 1024
    content = file.file.read(limit + 1)
    if len(content) > limit:
        raise HTTPException(413, f"A Filing may be at most {settings.max_upload_mb} MB.")
    if not content.startswith(b"%PDF-"):
        raise HTTPException(415, "A Filing must be a PDF.")

    digest = hashlib.sha256(content).hexdigest()
    # The stored name comes from the content, never from what the client sent.
    path = settings.data_dir / "filings" / str(user_id) / f"{digest}.pdf"
    duplicate = HTTPException(409, "This Filing has already been uploaded.")
    try:
        with sessions.begin() as session:
            filing = session.scalar(
                select(Filing)
                .where(Filing.user_id == user_id, Filing.sha256 == digest)
                .with_for_update()
            )
            if filing is None:
                filing = Filing(
                    user_id=user_id,
                    name=file.filename or "filing.pdf",
                    sha256=digest,
                    path=str(path),
                )
                session.add(filing)
            elif filing.latest_job.status != "failed":
                raise duplicate
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(content)
            job = IngestionJob(user_id=user_id, filing=filing, status="queued")
            session.add(job)
    except IntegrityError as error:  # two uploads of the same file at once
        raise duplicate from error

    state = request.app.state
    state.answer_cache.clear(user_id)  # a new Filing may change any Answer
    background.add_task(
        run_ingestion, sessions, state.parser, state.providers.embedder, state.index, job.id
    )
    return JobStarted(filing_id=filing.id, job_id=job.id, status=job.status)


@router.get("/filings", response_model=list[FilingOut])
def list_filings(request: Request, user_id: CurrentUser) -> list[FilingOut]:
    with request.app.state.sessions() as session:
        filings = session.scalars(
            select(Filing).where(Filing.user_id == user_id).order_by(Filing.created_at.desc())
        )
        return [
            FilingOut(
                id=filing.id,
                name=filing.name,
                status=filing.latest_job.status,
                job_id=filing.latest_job.id,
                created_at=filing.created_at,
            )
            for filing in filings
        ]


@router.get("/jobs/{job_id}", response_model=JobOut)
def get_job(request: Request, user_id: CurrentUser, job_id: uuid.UUID) -> IngestionJob:
    with request.app.state.sessions() as session:
        job = session.get(IngestionJob, job_id)
        if job is None or job.user_id != user_id:
            raise HTTPException(404, "No such Ingestion job.")
        return job


@router.get("/filings/{filing_id}/chunks", response_model=list[ChunkOut])
def list_chunks(request: Request, user_id: CurrentUser, filing_id: uuid.UUID) -> list[ChunkRecord]:
    with request.app.state.sessions() as session:
        _owned_filing(session, filing_id, user_id)
        return list(
            session.scalars(
                select(ChunkRecord)
                .where(ChunkRecord.filing_id == filing_id)
                .order_by(ChunkRecord.position)
            )
        )


@router.get("/filings/{filing_id}/file")
def open_file(request: Request, user_id: CurrentUser, filing_id: uuid.UUID) -> FileResponse:
    with request.app.state.sessions() as session:
        filing = _owned_filing(session, filing_id, user_id)
        return FileResponse(
            filing.path,
            media_type="application/pdf",
            filename=filing.name,
            content_disposition_type="inline",
        )


def _owned_filing(session: Session, filing_id: uuid.UUID, user_id: uuid.UUID) -> Filing:
    filing = session.get(Filing, filing_id)
    if filing is None or filing.user_id != user_id:
        raise HTTPException(404, "No such Filing.")
    return filing
