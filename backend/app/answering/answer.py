"""Answers a Question from Evidence, reporting progress as typed events."""

import logging
import uuid
from collections.abc import Iterator
from dataclasses import asdict, dataclass
from typing import Any, Literal, cast

from pydantic_core import to_jsonable_python
from sqlalchemy.orm import Session, sessionmaker

from app.answering.conversations import join_conversation
from app.answering.graph import Agent, Draft
from app.core.config import Settings
from app.db.models import EvidenceRecord, Message
from app.evidence import Evidence
from app.providers.base import ProviderError
from app.providers.factory import Providers
from app.retrieval.retrieval import Retrieval

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class Event:
    type: Literal["step", "generating", "done", "error"]
    data: dict[str, Any]


class Answering:
    def __init__(
        self,
        sessions: sessionmaker[Session],
        retrieval: Retrieval,
        providers: Providers,
        settings: Settings,
    ) -> None:
        self._sessions = sessions
        self._agent = Agent(retrieval, providers, settings)

    def answer(
        self, question: str, user_id: uuid.UUID, conversation_id: uuid.UUID | None = None
    ) -> Iterator[Event]:
        """Always ends with one `done` or one `error` event.

        The Answer joins the analyst's Conversation, or starts one.
        """
        try:
            yield from self._answer(question, user_id, conversation_id)
        except ProviderError as error:
            yield Event("error", {"message": str(error)})
        except Exception:
            log.exception("Answering crashed")
            yield Event("error", {"message": "Something went wrong. See the server log."})

    def _answer(
        self, question: str, user_id: uuid.UUID, conversation_id: uuid.UUID | None
    ) -> Iterator[Event]:
        state: dict[str, Any] = {}
        for mode, item in self._agent.graph.stream(
            {"question": question, "user_id": user_id}, stream_mode=["custom", "values"]
        ):
            if mode == "custom":
                yield Event(*item)
            else:
                state = cast(dict[str, Any], item)
        draft: Draft = state["draft"]
        evidence: list[Evidence] = state["evidence"]
        checks: dict[str, Any] = to_jsonable_python(
            {
                "figures": draft.figures,
                "unsupported": draft.unsupported,
                "uncited": draft.uncited,
                "skipped": state["skipped"],
            }
        )
        answer_id, conversation_id = self._save(
            question, draft.content, checks, evidence, user_id, conversation_id
        )
        citations = [
            {"marker": n, "evidence": to_jsonable_python(asdict(evidence[n - 1]))}
            for n in draft.cited
        ]
        yield Event(
            "done",
            {
                "answer_id": str(answer_id),
                "conversation_id": str(conversation_id),
                "content": draft.content,
                "citations": citations,
                **checks,
                "routes": state["routes"],
                "reranked": state["reranked"],
            },
        )

    def _save(
        self,
        question: str,
        content: str,
        checks: dict[str, Any],
        evidence: list[Evidence],
        user_id: uuid.UUID,
        conversation_id: uuid.UUID | None,
    ) -> tuple[uuid.UUID, uuid.UUID]:
        with self._sessions.begin() as session:
            conversation = join_conversation(session, conversation_id, user_id, question)
            asked = Message(
                user_id=user_id, conversation=conversation, role="question", content=question
            )
            answer = Message(
                user_id=user_id,
                conversation=conversation,
                role="answer",
                content=content,
                question=asked,
                checks=checks,
            )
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
        return answer.id, conversation.id
