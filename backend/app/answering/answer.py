"""Answers a Question from Evidence, reporting progress as typed events."""

import logging
import uuid
from collections.abc import Iterator
from dataclasses import asdict, dataclass
from typing import Any, Literal

from pydantic_core import to_jsonable_python
from sqlalchemy.orm import Session, sessionmaker

from app.answering.citations import resolve_citations
from app.answering.prompt import build_prompt
from app.db.models import EvidenceRecord, Message
from app.evidence import Evidence
from app.providers.base import ChatModel, ProviderError
from app.retrieval.retrieval import Retrieval

log = logging.getLogger(__name__)

NO_EVIDENCE = "I don't know. I found nothing about this in your Filings."


@dataclass(frozen=True)
class Event:
    type: Literal["retrieving", "generating", "done", "error"]
    data: dict[str, Any]


class Answering:
    def __init__(
        self,
        sessions: sessionmaker[Session],
        retrieval: Retrieval,
        chat: ChatModel,
        k: int,
        max_prompt_tokens: int,
    ) -> None:
        self._sessions, self._retrieval, self._chat = sessions, retrieval, chat
        self._k, self._max_prompt_tokens = k, max_prompt_tokens

    def answer(self, question: str, user_id: uuid.UUID) -> Iterator[Event]:
        """Always ends with one `done` or one `error` event."""
        try:
            yield from self._answer(question, user_id)
        except ProviderError as error:
            yield Event("error", {"message": str(error)})
        except Exception:
            log.exception("Answering crashed")
            yield Event("error", {"message": "Something went wrong. See the server log."})

    def _answer(self, question: str, user_id: uuid.UUID) -> Iterator[Event]:
        yield Event("retrieving", {})
        found = self._retrieval.retrieve(question, user_id, self._k)
        messages, evidence = build_prompt(question, found.evidence, self._max_prompt_tokens)
        yield Event("generating", {"delta": "", "evidence_count": len(evidence)})
        if evidence:
            pieces = []
            for piece in self._chat.stream(messages):
                pieces.append(piece)
                yield Event("generating", {"delta": piece})
            content, cited = resolve_citations("".join(pieces), len(evidence))
        else:
            content, cited = NO_EVIDENCE, []
        answer_id = self._save(question, content, evidence, user_id)
        citations = [
            {"marker": n, "evidence": to_jsonable_python(asdict(evidence[n - 1]))} for n in cited
        ]
        yield Event(
            "done",
            {
                "answer_id": str(answer_id),
                "content": content,
                "citations": citations,
                "reranked": found.strength.reranked,
            },
        )

    def _save(
        self, question: str, content: str, evidence: list[Evidence], user_id: uuid.UUID
    ) -> uuid.UUID:
        with self._sessions.begin() as session:
            asked = Message(user_id=user_id, role="question", content=question)
            answer = Message(user_id=user_id, role="answer", content=content, question=asked)
            session.add_all([asked, answer])
            session.add_all(
                EvidenceRecord(
                    user_id=user_id,
                    message=answer,
                    marker=marker,
                    kind=item.kind,
                    text=item.text,
                    location=to_jsonable_python(asdict(item.location)),
                    figures=to_jsonable_python([asdict(figure) for figure in item.figures]),
                )
                for marker, item in enumerate(evidence, start=1)
            )
        return answer.id
