"""Asks every Eval question in every mode, judges each Answer, and saves both as it goes.

A free usage limit pauses the run. Running it again carries on from what was saved.
"""

import sys
import time
import uuid
from collections.abc import Callable, Iterator, Mapping, Sequence
from dataclasses import asdict, replace
from functools import partial
from typing import Any

from fastapi import FastAPI
from sqlalchemy import select

from app.db.models import DEFAULT_USER_ID, EvidenceRecord
from app.evidence import (
    Evidence,
    Figure,
    FilingLocation,
    QueryLocation,
    SourceLocation,
    WebLocation,
)
from app.number_check import check_figures
from app.providers.base import (
    RATE_LIMITED,
    BudgetExhausted,
    ChatMessage,
    ChatModel,
    ProviderError,
)
from app.providers.factory import Providers
from app.tracing import root_span
from evals.cache import Key, RunStore
from evals.judge import judge
from evals.questions import Question
from evals.scoring import scores

ATTEMPTS = 3  # the free per-minute limit may need waiting out
FAILURES = 3  # this many in a row means something is broken, not one hard Question
RERANK_SKIPPED = "Reranking was skipped, so this would not measure hybrid search."
# Parts of the agent that, silently passed over, would leave it unmeasured.
REQUIRED = ("routing", "grading", "filings", "table", "web", "verification", "rewrite", "direct")


class Paused(Exception):
    """The run stopped early. What was finished is saved."""

    def __init__(self, reason: str, unfinished: Mapping[Key, str]) -> None:
        super().__init__(reason)
        self.unfinished = dict(unfinished)


class Meter:
    """What one Answer used: tokens, time spent waiting on limits, and whether it hit one."""

    def __init__(self, sleep: Callable[[float], None] = time.sleep) -> None:
        self._sleep = sleep
        self.start()

    def start(self) -> None:
        self.tokens: dict[str, dict[str, int]] = {}
        self.waited = 0.0
        self.limited = False

    def add(self, model: str, prompt: int, completion: int) -> None:
        used = self.tokens.setdefault(model, {"prompt": 0, "completion": 0})
        used["prompt"] += prompt
        used["completion"] += completion

    def sleep(self, seconds: float) -> None:
        self.waited += seconds
        self._sleep(seconds)

    def note(self, error: ProviderError) -> None:
        if isinstance(error, BudgetExhausted) or str(error) == RATE_LIMITED:
            self.limited = True

    def watch(self, providers: Providers) -> Providers:
        """The same Providers, noting a limit even where the agent passes over the failure."""
        return replace(
            providers,
            chat=_Watched(providers.chat, self),
            sql_chat=_Watched(providers.sql_chat, self),
            small_chat=_Watched(providers.small_chat, self),
            embedder=_Watched(providers.embedder, self),
            reranker=_Watched(providers.reranker, self),
        )


class _Watched:
    def __init__(self, inner: Any, meter: Meter) -> None:
        self._inner, self._meter = inner, meter

    def stream(self, messages: Sequence[ChatMessage]) -> Iterator[str]:
        try:
            yield from self._inner.stream(messages)
        except ProviderError as error:
            self._meter.note(error)
            raise

    def embed(self, texts: Sequence[str]) -> list[list[float]]:
        try:
            return list(self._inner.embed(texts))
        except ProviderError as error:
            self._meter.note(error)
            raise

    def rerank(self, question: str, texts: Sequence[str]) -> list[float]:
        try:
            return list(self._inner.rerank(question, texts))
        except ProviderError as error:
            self._meter.note(error)
            raise


class _Limited(ProviderError):
    """A free usage limit was reached."""


class Runner:
    def __init__(
        self,
        apps: Mapping[str, FastAPI],  # by mode, each with Providers the meter watches
        store: RunStore,
        judge_chat: ChatModel,
        meter: Meter,
        pause: float = 0,  # seconds between Answers
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self._apps, self._store, self._judge = apps, store, judge_chat
        self._meter, self._pause, self._sleep = meter, pause, sleep

    def run(self, questions: Sequence[Question]) -> dict[Key, str]:
        """Finishes what it can, and says why for anything it could not."""
        saved = self._store.load(questions)
        unfinished: dict[Key, str] = {}
        failures = 0
        asked = False
        # A Question in every mode before the next, so a partial run compares like with like.
        for question in questions:
            for mode, app in self._apps.items():
                record = saved.get((mode, question.id))
                if record and record["judgement"]:
                    continue
                try:
                    if record is None:
                        if asked:
                            self._sleep(self._pause)
                        asked = True
                        record = self._attempt(partial(self._answer, mode, app, question))
                        self._store.save(question, record)
                    judged = self._attempt(partial(self._judged, question, record))
                    self._store.save(question, {**record, "judgement": judged})
                except _Limited as error:
                    unfinished[(mode, question.id)] = str(error)
                    raise Paused(str(error), unfinished) from error
                except ProviderError as error:
                    unfinished[(mode, question.id)] = str(error)
                    _say(f"{mode} {question.id} unfinished: {error}")
                    failures += 1
                    if failures == FAILURES:
                        reason = f"{FAILURES} failures in a row. The last: {error}"
                        raise Paused(reason, unfinished) from error
                else:
                    failures = 0
                    marked = scores(question, {**record, "judgement": judged})
                    _say(f"{mode} {question.id} correct={marked.correct}")
        return unfinished

    def _attempt(self, work: Callable[[], dict[str, Any]]) -> dict[str, Any]:
        for attempt in range(ATTEMPTS):
            if attempt:
                self._sleep(self._pause * 2)
            self._meter.start()
            try:
                return work()
            except ProviderError as error:
                self._meter.note(error)
                if attempt == ATTEMPTS - 1:
                    if self._meter.limited:
                        raise _Limited(str(error)) from error
                    raise
        raise AssertionError("unreachable")

    def _judged(self, question: Question, record: Mapping[str, Any]) -> dict[str, Any]:
        return judge(self._judge, question, record["answer"], record["evidence"])

    def _answer(self, mode: str, app: FastAPI, question: Question) -> dict[str, Any]:
        began = time.monotonic()
        with root_span(
            f"eval {mode} {question.id}", mode=mode, question_id=question.id
        ) as trace_id:
            last = list(app.state.answering.answer(question.question, DEFAULT_USER_ID))[-1]
        seconds = time.monotonic() - began - self._meter.waited
        if last.type != "done":
            raise ProviderError(last.data["message"])
        done = last.data
        if missed := [name for name in done["skipped"] if name in REQUIRED]:
            raise ProviderError(f"The agent passed over {', '.join(missed)}.")
        hybrid = app.state.settings.retrieval_mode == "hybrid"
        if hybrid and "filings" in done["routes"] and not done["reranked"]:
            raise ProviderError(RERANK_SKIPPED)
        evidence = _evidence(app, uuid.UUID(done["answer_id"]))
        figures = check_figures(
            done["content"], [_restored(e) for e in evidence], question.question
        )
        return {
            "mode": mode,
            "id": question.id,
            "answer": done["content"],
            "routes": done["routes"],
            "skipped": done["skipped"],
            "evidence": evidence,
            "figures": [{**asdict(f), "markers": list(f.markers)} for f in figures],
            "seconds": round(max(seconds, 0), 2),
            "tokens": self._meter.tokens,
            "trace_id": trace_id,
            "judgement": None,
        }


def _evidence(app: FastAPI, answer_id: uuid.UUID) -> list[dict[str, Any]]:
    """Everything the model was given, in marker order, not only what it cited."""
    with app.state.sessions() as session:
        records = session.scalars(
            select(EvidenceRecord)
            .where(EvidenceRecord.message_id == answer_id)
            .order_by(EvidenceRecord.marker)
        )
        return [
            {"kind": r.kind, "text": r.text, "location": r.location, "figures": r.figures}
            for r in records
        ]


def _restored(item: Mapping[str, Any]) -> Evidence:
    held = item["location"]
    location: SourceLocation
    if "filing_id" in held:
        location = FilingLocation(**held)
    elif "query" in held:
        location = QueryLocation(**held)
    else:
        location = WebLocation(**held)
    figures = tuple(Figure(**figure) for figure in item["figures"])
    return Evidence(item["kind"], item["text"], location, figures=figures)


def _say(line: str) -> None:
    print(line, file=sys.stderr, flush=True)
