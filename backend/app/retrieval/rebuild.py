"""Rebuild the vector index from Postgres: `uv run python -m app.retrieval.rebuild`."""

from sqlalchemy import update
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings
from app.db.models import ChunkRecord
from app.db.session import make_session_factory
from app.providers.base import Embedder
from app.providers.factory import real_providers
from app.retrieval.index import VectorIndex
from app.retrieval.indexing import index_pending_chunks


def rebuild_index(sessions: sessionmaker[Session], embedder: Embedder, index: VectorIndex) -> None:
    with sessions.begin() as session:
        session.execute(update(ChunkRecord).values(indexed=False))
    index_pending_chunks(sessions, embedder, index)


if __name__ == "__main__":
    settings = Settings()
    sessions = make_session_factory(settings)
    rebuild_index(
        sessions,
        real_providers(settings, sessions).embedder,
        VectorIndex(settings.data_dir / "chroma"),
    )
