"""The exact answer cache: the same Question over the same sources gets the same Answer.

The key holds everything an Answer depends on, so a change to any of it misses. Questions
about the present and Answers that used the web are never kept.
"""

import hashlib
import json
import re
import uuid
from dataclasses import asdict, dataclass
from datetime import timedelta
from pathlib import Path
from typing import Any

from pydantic_core import to_jsonable_python
from sqlalchemy import ColumnElement, delete, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session, sessionmaker

from app.answering.now import asks_about_now
from app.core.config import Settings
from app.db.models import CachedAnswer, ChunkRecord, Filing
from app.evidence import Evidence, from_stored
from app.providers.cloudflare import EMBED_MODEL, RERANK_MODEL


def _code_version() -> str:
    """Changes with any change to the code or prompts that shape an Answer."""
    app = Path(__file__).parents[1]
    digest = hashlib.sha256()
    for part in ("answering", "retrieval", "tablequery", "providers", "number_check.py",
                 "evidence.py", "web_search.py"):  # fmt: skip
        path = app / part
        for source in sorted(path.rglob("*.py")) if path.is_dir() else [path]:
            digest.update(source.read_bytes())
    return digest.hexdigest()[:16]


CODE_VERSION = _code_version()
# The settings an Answer depends on.
SHAPING = (
    "groq_model",
    "groq_small_model",
    "openrouter_model",
    "gemini_model",
    "retrieval_mode",
    "retrieval_k",
    "min_dense_score",
    "min_rerank_score",
    "max_prompt_tokens",
    "max_answer_tokens",
    "max_small_tokens",
    "agent",
    "grading",
    "verification",
    "table_query",
    "web_search",
)


@dataclass(frozen=True)
class Kept:
    content: str
    cited: list[int]
    checks: dict[str, Any]
    evidence: list[Evidence]
    routes: list[str]
    reranked: bool


class AnswerCache:
    def __init__(self, sessions: sessionmaker[Session], settings: Settings) -> None:
        self._sessions, self._settings = sessions, settings

    def key(self, question: str, user_id: uuid.UUID) -> str | None:
        """Where this Question's Answer would be, or None if it must not be cached."""
        if not self._settings.answer_cache or asks_about_now(question):
            return None
        with self._sessions() as session:
            filings = session.execute(
                select(Filing.sha256, Filing.name, func.count(ChunkRecord.id))
                .outerjoin(ChunkRecord, (ChunkRecord.filing_id == Filing.id) & ChunkRecord.indexed)
                .where(Filing.user_id == user_id)
                .group_by(Filing.id)
                .order_by(Filing.sha256)
            ).all()
        sec = self._settings.sec_database
        loaded = [sec.stat().st_size, sec.stat().st_mtime_ns] if sec.is_file() else None
        parts = [
            str(user_id),
            _normalised(question),
            [list(row) for row in filings],
            [getattr(self._settings, name) for name in SHAPING],
            [EMBED_MODEL, RERANK_MODEL],
            loaded,
            CODE_VERSION,
        ]
        return hashlib.sha256(json.dumps(parts).encode()).hexdigest()

    def get(self, key: str) -> Kept | None:
        with self._sessions() as session:
            row = session.scalar(
                select(CachedAnswer).where(CachedAnswer.key == key, ~self._expired())
            )
            if row is None:
                return None
            made = row.answer
        made["evidence"] = [from_stored(**item) for item in made["evidence"]]
        return Kept(**made)

    def put(self, key: str, user_id: uuid.UUID, kept: Kept) -> None:
        made = to_jsonable_python(asdict(kept))
        self.prune()
        with self._sessions.begin() as session:
            session.execute(
                insert(CachedAnswer)
                .values(key=key, user_id=user_id, version=CODE_VERSION, answer=made)
                .on_conflict_do_nothing()
            )

    def prune(self) -> None:
        """Removes expired Answers, and those made by earlier code, which nothing can find."""
        stale = self._expired() | (CachedAnswer.version != CODE_VERSION)
        with self._sessions.begin() as session:
            session.execute(delete(CachedAnswer).where(stale))

    def _expired(self) -> ColumnElement[bool]:
        # Counted from when the Answer was made: reusing it does not extend its life.
        kept = timedelta(hours=self._settings.answer_cache_hours)
        return CachedAnswer.created_at < func.now() - kept

    def clear(self, user_id: uuid.UUID) -> None:
        with self._sessions.begin() as session:
            session.execute(delete(CachedAnswer).where(CachedAnswer.user_id == user_id))


def _normalised(question: str) -> str:
    """Case, spacing and a closing mark do not change what is asked."""
    return re.sub(r"[\s?.!]+$", "", " ".join(question.split()).casefold())
