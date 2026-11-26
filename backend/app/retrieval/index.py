"""The vector index. Holds only ids and vectors, and can be rebuilt (ADR 0002)."""

import uuid
from collections.abc import Sequence
from pathlib import Path

import chromadb
import numpy as np
from chromadb.config import Settings as ChromaSettings


class VectorIndex:
    def __init__(self, path: Path) -> None:
        client = chromadb.PersistentClient(
            path=str(path), settings=ChromaSettings(anonymized_telemetry=False)
        )
        self._collection = client.get_or_create_collection(
            "chunks", configuration={"hnsw": {"space": "cosine"}}, embedding_function=None
        )

    def add(
        self,
        chunk_ids: Sequence[uuid.UUID],
        vectors: Sequence[Sequence[float]],
        user_id: uuid.UUID,
    ) -> None:
        self._collection.upsert(
            ids=[str(chunk_id) for chunk_id in chunk_ids],
            embeddings=np.asarray(vectors, dtype=np.float32),
            metadatas=[{"user_id": str(user_id)} for _ in chunk_ids],
        )

    def vectors(self, chunk_ids: Sequence[uuid.UUID]) -> dict[uuid.UUID, list[float]]:
        found = self._collection.get(ids=[str(i) for i in chunk_ids], include=["embeddings"])
        embeddings = found["embeddings"]
        assert embeddings is not None
        return {
            uuid.UUID(chunk_id): [float(v) for v in vector]
            for chunk_id, vector in zip(found["ids"], embeddings, strict=True)
        }

    def clear(self) -> None:
        if ids := self._collection.get(include=[])["ids"]:
            self._collection.delete(ids=ids)

    def nearest(
        self, vector: Sequence[float], user_id: uuid.UUID, count: int
    ) -> list[tuple[uuid.UUID, float]]:
        """Chunk ids with cosine similarity, closest first."""
        found = self._collection.query(
            query_embeddings=np.asarray([vector], dtype=np.float32),
            n_results=count,
            where={"user_id": str(user_id)},
            include=["distances"],
        )
        distances = (found["distances"] or [[]])[0]
        return [
            (uuid.UUID(chunk_id), 1 - distance)
            for chunk_id, distance in zip(found["ids"][0], distances, strict=True)
        ]
