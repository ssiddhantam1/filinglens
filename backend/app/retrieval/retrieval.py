"""Finds Evidence for a Question among one user's Chunks.

Owns user isolation and the choice of search mode, so callers pass only the
Question, the user and how many Chunks they want.
"""

import logging
import re
import uuid
from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass
from typing import Literal

from opentelemetry.trace import Span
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
        with tracing.step("retrieval", "RETRIEVER") as span:
            tracing.note(span, given={"question": question, "mode": self._mode, "chunks": k})
            found = self._retrieve(question, user_id, k, span)
            span.set_attribute(tracing.EVIDENCE_COUNT, len(found.evidence))
            return found

    def _retrieve(self, question: str, user_id: uuid.UUID, k: int, span: Span) -> Retrieved:
        [vector] = self._embedder.embed([question])
        # Extra hits make up for any that no longer exist in Postgres.
        with tracing.step("dense search", "RETRIEVER") as searched:
            tracing.note(searched, given={"question": question, "top": CANDIDATES})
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
            _noted(searched, dense[:CANDIDATES], similarity, chunks)

        scores: dict[uuid.UUID, float] = similarity
        reranked = False
        if self._mode == "dense":
            best = dense[:k]
        else:
            with tracing.step("keyword search", "RETRIEVER") as searched:
                tracing.note(searched, given={"words": _tokens(question), "top": CANDIDATES})
                matched = _keyword_ranking(question, list(chunks.values()))
                keyword = list(matched)
                _noted(searched, keyword[:CANDIDATES], matched, chunks)
            with tracing.step("fusion", "RETRIEVER") as searched:
                tracing.note(searched, given={"method": "reciprocal rank fusion", "k": RRF_K})
                fused = _fuse(dense[:CANDIDATES], keyword[:CANDIDATES])
                candidates = list(fused)[:CANDIDATES]
                _noted(searched, candidates, fused, chunks)
            best = candidates[:k]
            if candidates:
                try:
                    values = self._reranker.rerank(question, [chunks[i].text for i in candidates])
                except ProviderError as error:
                    log.warning("Reranking skipped: %s", error)
                else:
                    scores = dict(zip(candidates, values, strict=True))
                    ordered = sorted(candidates, key=lambda i: scores[i], reverse=True)
                    best = ordered[:k]
                    reranked = True
                    with tracing.step("rerank order", "RETRIEVER") as searched:
                        tracing.note(searched, given={"candidates": len(candidates)})
                        _noted(searched, ordered, scores, chunks)

        threshold = self._min_rerank_score if reranked else self._min_dense_score
        found = [scores.get(chunk_id, 0.0) for chunk_id in best]
        strength = Strength(
            top_score=max(found, default=0.0),
            above_threshold=sum(score >= threshold for score in found),
            reranked=reranked,
        )
        tracing.note(
            span,
            made={
                "chosen": _rows(best, scores, chunks),
                "reranked": reranked,
                "strength": asdict(strength),
            },
        )
        return Retrieved(
            evidence=[item for chunk_id in best for item in evidence_from(chunks[chunk_id])],
            strength=strength,
        )


PREVIEW = 80  # characters of a Chunk shown in a ranking


def _rows(
    ranked: Sequence[uuid.UUID],
    scores: Mapping[uuid.UUID, float],
    chunks: Mapping[uuid.UUID, ChunkRecord],
) -> list[dict[str, object]]:
    return [
        {
            "rank": rank,
            "score": round(float(scores.get(chunk_id, 0.0)), 5),
            "filing": chunks[chunk_id].filing.name,
            "page": chunks[chunk_id].page,
            "text": " ".join(chunks[chunk_id].text.split())[:PREVIEW],
        }
        for rank, chunk_id in enumerate(ranked, start=1)
    ]


def _noted(
    span: Span,
    ranked: Sequence[uuid.UUID],
    scores: Mapping[uuid.UUID, float],
    chunks: Mapping[uuid.UUID, ChunkRecord],
) -> None:
    span.set_attribute(tracing.EVIDENCE_COUNT, len(ranked))
    tracing.note(span, made={"ranked": _rows(ranked, scores, chunks)})


def _tokens(text: str) -> list[str]:
    return re.findall(r"[a-z0-9]+", text.lower().replace(",", ""))


def _keyword_ranking(question: str, chunks: Sequence[ChunkRecord]) -> dict[uuid.UUID, float]:
    """BM25 over the user's Chunks, keeping only those that share a word. Best first."""
    if not chunks:
        return {}
    documents = [_tokens(chunk.text) for chunk in chunks]
    wanted = _tokens(question)
    scores = BM25Okapi(documents).get_scores(wanted)
    matches = [i for i, words in enumerate(documents) if set(wanted) & set(words)]
    ordered = sorted(matches, key=lambda i: scores[i], reverse=True)
    return {chunks[i].id: float(scores[i]) for i in ordered}


def _fuse(*rankings: Sequence[uuid.UUID]) -> dict[uuid.UUID, float]:
    """Reciprocal rank fusion: Chunks ranked well by either search come first."""
    totals: dict[uuid.UUID, float] = {}
    for ranking in rankings:
        for rank, chunk_id in enumerate(ranking):
            totals[chunk_id] = totals.get(chunk_id, 0) + 1 / (RRF_K + rank + 1)
    ordered = sorted(totals, key=lambda chunk_id: totals[chunk_id], reverse=True)
    return {chunk_id: totals[chunk_id] for chunk_id in ordered}
