import uuid

from sqlalchemy import select, update
from sqlalchemy.orm import Session, sessionmaker

from app.db.models import ChunkRecord
from app.providers.base import Embedder
from app.retrieval.index import VectorIndex

# Progress is saved after each batch, so a stopped run resumes where it was.
BATCH_SIZE = 16


def index_pending_chunks(
    sessions: sessionmaker[Session],
    embedder: Embedder,
    index: VectorIndex,
    filing_id: uuid.UUID | None = None,
) -> None:
    """Embeds and indexes every Chunk (of one Filing, if given) not yet indexed."""
    query = select(ChunkRecord).where(ChunkRecord.indexed.is_(False))
    if filing_id:
        query = query.where(ChunkRecord.filing_id == filing_id)
    query = query.order_by(ChunkRecord.filing_id, ChunkRecord.position).limit(BATCH_SIZE)
    while True:
        with sessions() as session:
            batch = list(session.scalars(query))
        if not batch:
            return
        vectors = embedder.embed([chunk.text for chunk in batch])
        for user_id in {chunk.user_id for chunk in batch}:
            owned = [(c.id, v) for c, v in zip(batch, vectors, strict=True) if c.user_id == user_id]
            index.add([i for i, _ in owned], [v for _, v in owned], user_id)
        with sessions.begin() as session:
            session.execute(
                update(ChunkRecord)
                .where(ChunkRecord.id.in_([chunk.id for chunk in batch]))
                .values(indexed=True)
            )
