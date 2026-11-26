import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from sqlalchemy.exc import SQLAlchemyError

from app.api import filings, health
from app.core.config import Settings
from app.db.session import make_session_factory
from app.ingestion.docling_parser import DoclingParser
from app.ingestion.jobs import fail_interrupted_jobs
from app.ingestion.parser import Parser

log = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    try:
        fail_interrupted_jobs(app.state.sessions)
    except SQLAlchemyError:
        log.exception("Could not check for interrupted Ingestion jobs")
    yield


def create_app(settings: Settings | None = None, parser: Parser | None = None) -> FastAPI:
    settings = settings or Settings()
    app = FastAPI(title="FilingLens", lifespan=lifespan)
    app.state.settings = settings
    app.state.sessions = make_session_factory(settings)
    app.state.parser = parser or DoclingParser()
    app.include_router(health.router)
    app.include_router(filings.router)
    return app
