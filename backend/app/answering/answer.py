"""Answers a Question from Evidence, reporting progress as typed events."""

import json
import logging
import uuid
from collections.abc import Iterator
from dataclasses import asdict, dataclass
from typing import Any, Literal, cast

from pydantic_core import to_jsonable_python
from sqlalchemy.orm import Session, sessionmaker

from app import tracing
from app.answering.cache import AnswerCache, Kept
from app.answering.conversations import join_conversation
from app.answering.graph import Agent, Draft
from app.answering.traces import Traces
from app.core.config import Settings
from app.db.models import EvidenceRecord, Message
from app.evidence import Evidence
from app.providers.base import ProviderError
from app.providers.factory import Providers
from app.retrieval.retrieval import Retrieval

log = logging.getLogger(__name__)

CRASHED = "Something went wrong. See the server log."


class _Failed(Exception):
    """A Question that got no Answer, with the trace that shows why."""

    def __init__(self, cause: Exception, message: str, trace_id: str | None) -> None:
        super().__init__(message)
        self.cause, self.message, self.trace_id = cause, message, trace_id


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
        traces: Traces,
        cache: AnswerCache,
    ) -> None:
        self._sessions, self._traces, self._cache = sessions, traces, cache
        self._agent = Agent(retrieval, providers, settings)

    def answer(
        self, question: str, user_id: uuid.UUID, conversation_id: uuid.UUID | None = None
    ) -> Iterator[Event]:
        """Always ends with one `done` or one `error` event.

        The Answer joins the analyst's Conversation, or starts one.
        """
        try:
            yield from self._answer(question, user_id, conversation_id)
        except _Failed as failure:
            if not isinstance(failure.cause, ProviderError):
                log.error("Answering crashed", exc_info=failure.cause)
            data: dict[str, Any] = {"message": failure.message}
            if failure.trace_id:
                data["trace_id"] = failure.trace_id
            yield Event("error", data)
        except Exception:
            log.exception("Answering crashed")
            yield Event("error", {"message": CRASHED})

    def _answer(
        self, question: str, user_id: uuid.UUID, conversation_id: uuid.UUID | None
    ) -> Iterator[Event]:
        key = self._cache.key(question, user_id)
        if key and (kept := self._cache.get(key)):
            yield from self._reused(kept, question, user_id, conversation_id)
            return
        state: dict[str, Any] = {}
        answer_id = uuid.uuid4()
        with tracing.collecting(str(answer_id)) as traced:
            try:
                for mode, item in self._agent.graph.stream(
                    {"question": question, "user_id": user_id},
                    # Names the Answer in its trace.
                    config={"run_name": "answer", "metadata": {"answer_id": str(answer_id)}},
                    stream_mode=["custom", "values"],
                ):
                    if mode == "custom":
                        yield Event(*item)
                    else:
                        state = cast(dict[str, Any], item)
            except Exception as error:
                message = str(error) if isinstance(error, ProviderError) else CRASHED
                collected = _described(traced(), question, {"error": message})
                trace_id = self._traces.save(
                    collected,
                    user_id,
                    question,
                    conversation_id=conversation_id,
                    error=message,
                )
                raise _Failed(error, message, trace_id) from error
            collected = traced()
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
        kept = Kept(
            draft.content, draft.cited, checks, evidence, state["routes"], state["reranked"]
        )
        # An Answer that rests on the web, or was made with a step missing, is not kept.
        if key and not state["skipped"] and "web" not in state.get("found", {}):
            self._cache.put(key, user_id, kept)
        conversation_id = self._save(
            answer_id, question, draft.content, checks, evidence, user_id, conversation_id
        )
        made = {
            "answer": draft.content,
            "cited": draft.cited,
            "sources searched": state["routes"],
            "passed over": state["skipped"],
        }
        trace_id = self._traces.save(
            _described(collected, question, made), user_id, question, answer_id, conversation_id
        )
        yield _done(kept, answer_id, trace_id, conversation_id, cached=False)

    def _reused(
        self, kept: Kept, question: str, user_id: uuid.UUID, conversation_id: uuid.UUID | None
    ) -> Iterator[Event]:
        yield Event("step", {"step": "cache", "message": "Reusing the saved answer"})
        answer_id = uuid.uuid4()
        made = {"answer": kept.content, "cited": kept.cited, "sources searched": kept.routes}
        with tracing.collecting(str(answer_id)) as traced:
            with tracing.answer_step(str(answer_id)):
                with tracing.step("cache hit", "TOOL") as span:
                    tracing.note(span, given={"question": question}, made=made)
            collected = traced()
        conversation_id = self._save(
            answer_id,
            question,
            kept.content,
            kept.checks,
            kept.evidence,
            user_id,
            conversation_id,
        )
        trace_id = self._traces.save(
            _described(collected, question, made), user_id, question, answer_id, conversation_id
        )
        yield _done(kept, answer_id, trace_id, conversation_id, cached=True)

    def _save(
        self,
        answer_id: uuid.UUID,
        question: str,
        content: str,
        checks: dict[str, Any],
        evidence: list[Evidence],
        user_id: uuid.UUID,
        conversation_id: uuid.UUID | None,
    ) -> uuid.UUID:
        with self._sessions.begin() as session:
            conversation = join_conversation(session, conversation_id, user_id, question)
            asked = Message(
                user_id=user_id, conversation=conversation, role="question", content=question
            )
            answer = Message(
                id=answer_id,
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
        return conversation.id


def _described(
    collected: tracing.Collected, question: str, made: dict[str, Any]
) -> tracing.Collected:
    """Gives the step that stands for the whole run its input and output."""
    for step in collected.steps:
        if step["name"] == "answer":
            step["input"] = json.loads(tracing.as_json({"question": question}))
            step["output"] = json.loads(tracing.as_json(made))
    return collected


def _done(
    kept: Kept,
    answer_id: uuid.UUID,
    trace_id: str | None,
    conversation_id: uuid.UUID,
    cached: bool,
) -> Event:
    citations = [
        {"marker": n, "evidence": to_jsonable_python(asdict(kept.evidence[n - 1]))}
        for n in kept.cited
    ]
    return Event(
        "done",
        {
            "answer_id": str(answer_id),
            "trace_id": trace_id,
            "conversation_id": str(conversation_id),
            "content": kept.content,
            "citations": citations,
            **kept.checks,
            "routes": kept.routes,
            "reranked": kept.reranked,
            "cached": cached,
        },
    )
