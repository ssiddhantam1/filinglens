"""Remembers embeddings in Postgres, so the same text is never sent twice."""

import hashlib
from collections.abc import Sequence

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session, sessionmaker

from app import tracing
from app.db.models import CachedEmbedding
from app.providers.base import Embedder


class CachedEmbedder:
    def __init__(self, inner: Embedder, sessions: sessionmaker[Session], model: str) -> None:
        self._inner, self._sessions, self._model = inner, sessions, model

    def embed(self, texts: Sequence[str]) -> list[list[float]]:
        keys = [hashlib.sha256(f"{self._model}\0{text}".encode()).hexdigest() for text in texts]
        with self._sessions() as session:
            found: dict[str, list[float]] = {
                row.key: row.vector
                for row in session.scalars(
                    select(CachedEmbedding).where(CachedEmbedding.key.in_(keys))
                )
            }
        # By key, so a text repeated within one call is sent once too.
        missing = {key: text for key, text in zip(keys, texts, strict=True) if key not in found}
        if not missing:
            with tracing.step("embedding cache hit", "EMBEDDING") as span:
                tracing.note(span, given={"model": self._model, "texts": list(texts)})
                tracing.note(span, made={"vectors": len(texts), "sent to the Provider": 0})
        else:
            # A whole number arrives from JSON as an int, which cannot be stored among floats.
            vectors = [
                [float(value) for value in vector]
                for vector in self._inner.embed(list(missing.values()))
            ]
            made = dict(zip(missing, vectors, strict=True))
            found |= made
            with self._sessions.begin() as session:
                session.execute(
                    insert(CachedEmbedding)
                    .values(
                        [
                            {"key": key, "model": self._model, "vector": vector}
                            for key, vector in made.items()
                        ]
                    )
                    .on_conflict_do_nothing()
                )
        return [found[key] for key in keys]
