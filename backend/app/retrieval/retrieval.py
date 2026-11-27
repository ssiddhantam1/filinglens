"""Finds Evidence for a Question among one user's Chunks.

Owns user isolation and the choice of search mode, so callers pass only the
Question, the user and how many Chunks they want.
"""

import logging
import re
import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal

from openinference.semconv.trace import SpanAttributes
from rank_bm25 import BM25Okapi
from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload, sessionmaker

from app import tracing
from app.db.models import ChunkRecord, Filing
from app.evidence import Evidence
from app.providers.base import Embedder, ProviderError, Reranker
from app.retrieval.index import VectorIndex
from app.retrieval.rows import evidence_from

log = logging.getLogger(__name__)

CANDIDATES = 20  # taken from each search before fusing and reranking
RRF_K = 60  # the usual constant for reciprocal rank fusion

Mode = Literal["hybrid", "dense"]


@dataclass(frozen=True)
class Strength:
    top_score: float
    above_threshold: int
    reranked: bool  # which scale the two numbers are on


@dataclass(frozen=True)
class Retrieved:
    evidence: list[Evidence]  # best first; a Table chunk gives one per row
    strength: Strength


class Retrieval:
    def __init__(
        self,
        sessions: sessionmaker[Session],
        index: VectorIndex,
        embedder: Embedder,
        reranker: Reranker,
        mode: Mode,
        min_dense_score: float,
        min_rerank_score: float,
    ) -> None:
        self._sessions, self._index = sessions, index
        self._embedder, self._reranker = embedder, reranker
        self._mode: Mode = mode
        self._min_dense_score, self._min_rerank_score = min_dense_score, min_rerank_score

    def filing_names(self, user_id: uuid.UUID) -> list[str]:
        """The names of the user's Filings that can be searched, newest first."""
        with self._sessions() as session:
            return list(
                session.scalars(
                    select(Filing.name)
                    .where(
                        Filing.user_id == user_id,
                        select(ChunkRecord.id)
                        .where(ChunkRecord.filing_id == Filing.id, ChunkRecord.indexed)
                        .exists(),
                    )
                    .order_by(Filing.created_at.desc())
                )
            )

    def retrieve(self, question: str, user_id: uuid.UUID, k: int) -> Retrieved:
        """The Evidence from the k best Chunks, and how well it matches."""
        asked = {SpanAttributes.INPUT_VALUE: question}
        with tracing.step("retrieval", "RETRIEVER", asked) as span:
            found = self._retrieve(question, user_id, k)
            span.set_attribute(tracing.EVIDENCE_COUNT, len(found.evidence))
            span.set_attribute(
                SpanAttributes.OUTPUT_VALUE, "\n".join(item.text for item in found.evidence)
            )
            return found

    def _retrieve(self, question: str, user_id: uuid.UUID, k: int) -> Retrieved:
        [vector] = self._embedder.embed([question])
        # Extra hits make up for any that no longer exist in Postgres.
        similarity = dict(self._index.nearest(vector, user_id, max(CANDIDATES, k) * 2))
        with self._sessions() as session:
            chunks = {
                chunk.id: chunk
                for chunk in session.scalars(
                    select(ChunkRecord)
                    .options(joinedload(ChunkRecord.filing))
                    .where(ChunkRecord.user_id == user_id, ChunkRecord.indexed)
                )
            }
        dense = [chunk_id for chunk_id in similarity if chunk_id in chunks]

        scores: dict[uuid.UUID, float] = similarity
        reranked = False
        if self._mode == "dense":
            best = dense[:k]
        else:
            keyword = _keyword_ranking(question, list(chunks.values()))
            candidates = _fuse(dense[:CANDIDATES], keyword[:CANDIDATES])[:CANDIDATES]
            best = candidates[:k]
            if candidates:
                try:
                    values = self._reranker.rerank(question, [chunks[i].text for i in candidates])
                except ProviderError as error:
                    log.warning("Reranking skipped: %s", error)
                else:
                    scores = dict(zip(candidates, values, strict=True))
                    best = sorted(candidates, key=lambda i: scores[i], reverse=True)[:k]
                    reranked = True

        threshold = self._min_rerank_score if reranked else self._min_dense_score
        found = [scores.get(chunk_id, 0.0) for chunk_id in best]
        return Retrieved(
            evidence=[item for chunk_id in best for item in evidence_from(chunks[chunk_id])],
            strength=Strength(
                top_score=max(found, default=0.0),
                above_threshold=sum(score >= threshold for score in found),
                reranked=reranked,
            ),
        )


def _tokens(text: str) -> list[str]:
    return re.findall(r"[a-z0-9]+", text.lower().replace(",", ""))


def _keyword_ranking(question: str, chunks: Sequence[ChunkRecord]) -> list[uuid.UUID]:
    """BM25 over the user's Chunks, keeping only those that share a word."""
    if not chunks:
        return []
    documents = [_tokens(chunk.text) for chunk in chunks]
    wanted = _tokens(question)
    scores = BM25Okapi(documents).get_scores(wanted)
    matches = [i for i, words in enumerate(documents) if set(wanted) & set(words)]
    return [chunks[i].id for i in sorted(matches, key=lambda i: scores[i], reverse=True)]


def _fuse(*rankings: Sequence[uuid.UUID]) -> list[uuid.UUID]:
    """Reciprocal rank fusion: Chunks ranked well by either search come first."""
    totals: dict[uuid.UUID, float] = {}
    for ranking in rankings:
        for rank, chunk_id in enumerate(ranking):
            totals[chunk_id] = totals.get(chunk_id, 0) + 1 / (RRF_K + rank + 1)
    return sorted(totals, key=lambda chunk_id: totals[chunk_id], reverse=True)
