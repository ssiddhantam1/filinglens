import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from pydantic import SecretStr
from sqlalchemy.exc import SQLAlchemyError

from app import tracing
from app.accounts.accounts import Accounts
from app.accounts.sessions import SessionTokens
from app.answering.answer import Answering
from app.answering.cache import AnswerCache
from app.answering.conversations import Conversations
from app.answering.traces import Traces
from app.api import auth, conversations, filings, health, questions, traces
from app.core.config import Settings
from app.db.session import make_session_factory
from app.ingestion.docling_parser import DoclingParser
from app.ingestion.jobs import fail_interrupted_jobs
from app.ingestion.parser import Parser
from app.providers.factory import Providers, real_providers
from app.retrieval.index import VectorIndex
from app.retrieval.retrieval import Retrieval

log = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    try:
        fail_interrupted_jobs(app.state.sessions)
        app.state.traces.prune()
        app.state.answer_cache.prune()
    except SQLAlchemyError:
        log.exception("Could not check for interrupted Ingestion jobs")
    yield


def create_app(
    settings: Settings | None = None,
    parser: Parser | None = None,
    providers: Providers | None = None,
) -> FastAPI:
    settings = settings or Settings()
    app = FastAPI(title="FilingLens", lifespan=lifespan)
    app.state.settings = settings
    tracing.hide(
        [value.get_secret_value() for _, value in settings if isinstance(value, SecretStr)]
    )
    tracing.setup(
        settings.data_dir / "traces" / "trace.jsonl" if settings.trace_log else None,
        settings.tracing_endpoint,
        settings.tracing_project,
    )
    app.state.sessions = make_session_factory(settings)
    app.state.accounts = Accounts(app.state.sessions)
    app.state.session_tokens = SessionTokens(settings)
    app.state.parser = parser or DoclingParser()
    providers = providers or real_providers(settings, app.state.sessions)
    app.state.providers = providers
    app.state.index = VectorIndex(settings.data_dir / "chroma")
    app.state.retrieval = Retrieval(
        app.state.sessions,
        app.state.index,
        providers.embedder,
        providers.reranker,
        mode=settings.retrieval_mode,
        min_dense_score=settings.min_dense_score,
        min_rerank_score=settings.min_rerank_score,
    )
    app.state.traces = Traces(app.state.sessions, settings.trace_retention_days)
    app.state.answer_cache = AnswerCache(app.state.sessions, settings)
    app.state.answering = Answering(
        app.state.sessions,
        app.state.retrieval,
        providers,
        settings,
        app.state.traces,
        app.state.answer_cache,
    )
    app.state.conversations = Conversations(app.state.sessions)
    app.include_router(health.router)
    app.include_router(auth.router)
    app.include_router(filings.router)
    app.include_router(questions.router)
    app.include_router(conversations.router)
    app.include_router(traces.router)
    return app
