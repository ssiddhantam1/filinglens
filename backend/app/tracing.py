"""Traces each step of an Answer: its time, model calls, tokens and errors.

Spans stay on this computer. The steps of each Question, with what each was given and what it
made, are always handed back to be saved, for the app's Traces screen. A small log in the data
folder, one JSON line per step with no Question or Answer text, is on unless switched off.
Arize Phoenix, which also holds what each step read and wrote, receives them only when an
endpoint is set.
"""

import json
import logging
import re
import threading
from collections.abc import Callable, Iterator, Mapping, Sequence
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from openinference.instrumentation.langchain import LangChainInstrumentor, get_current_span
from openinference.semconv.resource import ResourceAttributes
from openinference.semconv.trace import SpanAttributes
from opentelemetry import trace
from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import ReadableSpan, SpanProcessor, TracerProvider
from opentelemetry.sdk.trace.export import (
    BatchSpanProcessor,
    SimpleSpanProcessor,
    SpanExporter,
    SpanExportResult,
)
from opentelemetry.trace import Span, Status, StatusCode

LOG_BYTES = 10_000_000  # then the log starts again, keeping one older file
FIELD_BYTES = 20_000  # the most kept of one step's input, or of its output
# What a step was given and made. Our own names, which the graph's instrumentation leaves alone.
GIVEN, MADE = "filinglens.input", "filinglens.output"
# Strings that look like a Provider key or a bearer token, whatever they came from.
_KEY = re.compile(r"(?:gsk_|sk-or-|sk-|AIza)[A-Za-z0-9_\-]{16,}|Bearer\s+[A-Za-z0-9._\-]{16,}")
_secrets: set[str] = set()
OPEN_TRACES = 100
# The agent's own steps. The graph traces its internal plumbing too, which only Phoenix gets.
STEPS = frozenset("answer route search grade search_again table web write check direct".split())
EVIDENCE_COUNT = "filinglens.evidence_count"
DETAIL = "filinglens.detail"

log = logging.getLogger(__name__)

_provider: TracerProvider | None = None
_configured: tuple[Path | None, str, str] | None = None


# The step this code is inside, below the graph's step that is running.
_enclosing: ContextVar[Span | None] = ContextVar("enclosing", default=None)


class _Collector(SpanProcessor):
    """Gathers the spans of the Answers someone is waiting to save."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._wanted: dict[str, list[ReadableSpan]] = {}  # by Answer id
        self._open: dict[int, list[ReadableSpan]] = {}  # by trace id, until it is complete

    def on_end(self, span: ReadableSpan) -> None:
        context = span.get_span_context()
        assert context
        answer_id = _metadata(span.attributes or {}).get("answer_id")
        with self._lock:
            if span.name == "answer" and answer_id:  # ends after all the Answer's steps
                spans = [*self._open.pop(context.trace_id, []), span]
                if answer_id in self._wanted:
                    self._wanted[answer_id] = spans
            elif span.parent is None:
                self._open.pop(context.trace_id, None)
            else:
                self._open.setdefault(context.trace_id, []).append(span)
                while len(self._open) > OPEN_TRACES:  # left by Answers that never finished
                    del self._open[next(iter(self._open))]

    @contextmanager
    def collecting(self, answer_id: str) -> Iterator[Callable[[], "Collected"]]:
        with self._lock:
            self._wanted[answer_id] = []
        try:
            yield lambda: _collected(self._wanted[answer_id])
        finally:
            with self._lock:
                self._wanted.pop(answer_id, None)


@dataclass(frozen=True)
class Collected:
    trace_id: str  # "" when nothing was traced
    steps: list[dict[str, Any]]


def _collected(spans: Sequence[ReadableSpan]) -> Collected:
    if not spans:
        return Collected("", [])
    context = spans[-1].get_span_context()
    assert context
    return Collected(format(context.trace_id, "032x"), _steps(spans))


_collector = _Collector()
collecting = _collector.collecting


def hide(secrets: Sequence[str]) -> None:
    """Values never to be kept in a trace, such as this app's own keys."""
    _secrets.update(secret for secret in secrets if len(secret) >= 8)


def current() -> Span:
    """The graph's step now running, to note things on."""
    return get_current_span() or trace.INVALID_SPAN


def note(span: Span, given: object = None, made: object = None) -> None:
    """Keeps what a step was given or made, cut to size and without keys."""
    if not span.is_recording():
        return
    for value, own, shared, mime in (
        (given, GIVEN, SpanAttributes.INPUT_VALUE, SpanAttributes.INPUT_MIME_TYPE),
        (made, MADE, SpanAttributes.OUTPUT_VALUE, SpanAttributes.OUTPUT_MIME_TYPE),
    ):
        if value is not None:
            written = as_json(value)
            span.set_attribute(own, written)
            span.set_attribute(shared, written)  # where Phoenix looks
            span.set_attribute(mime, "application/json")


def redacted(text: str) -> str:
    for secret in _secrets:
        text = text.replace(secret, "[removed]")
    return _KEY.sub("[removed]", text)


def as_json(value: object) -> str:
    """The value as JSON of a bounded size, shortening long strings and lists first."""
    for longest, most in ((None, 200), (4000, 100), (1000, 60), (300, 40), (100, 20)):
        shortened = _shortened(value, longest, most)
        written = json.dumps(shortened, ensure_ascii=False, default=str)
        if len(written.encode()) <= FIELD_BYTES:
            return written
    return json.dumps({"cut to fit": written[: FIELD_BYTES // 4]}, ensure_ascii=False)


def _shortened(value: object, longest: int | None, most: int) -> object:
    if isinstance(value, str):
        text = redacted(value).replace("\x00", "")  # which Postgres cannot keep
        longest = longest or FIELD_BYTES - 1000
        if len(text) <= longest:
            return text
        return f"{text[:longest]}… (cut from {len(text):,} characters)"
    if isinstance(value, Mapping):
        return {str(k): _shortened(v, longest, most) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        kept = [_shortened(item, longest, most) for item in value[:most]]
        return kept + ([f"… {len(value) - most} more"] if len(value) > most else [])
    if value is None or isinstance(value, (bool, int, float)):
        return value
    return _shortened(str(value), longest, most)


def setup(log_path: Path | None, endpoint: str = "", project: str = "filinglens") -> None:
    """Says where this process's spans go. Calling it again with other places replaces them."""
    global _provider, _configured
    wanted = (log_path, endpoint, project)
    if wanted == _configured:
        return
    if _provider:
        LangChainInstrumentor().uninstrument()
        _provider.shutdown()
        _provider = None
    _configured = wanted
    _provider = TracerProvider(resource=Resource.create({ResourceAttributes.PROJECT_NAME: project}))
    _provider.add_span_processor(_collector)
    if log_path:
        _provider.add_span_processor(SimpleSpanProcessor(JsonLinesLog(log_path)))
    if endpoint:
        _provider.add_span_processor(BatchSpanProcessor(OTLPSpanExporter(endpoint, timeout=5)))
    LangChainInstrumentor().instrument(tracer_provider=_provider)


def flush() -> None:
    if _provider:
        _provider.force_flush()


def start(name: str, kind: str, attributes: Mapping[str, Any] | None = None) -> Span:
    """A span under the step now running. The caller ends it."""
    if _provider is None:
        return trace.INVALID_SPAN
    # LangGraph's steps do not make their spans current, so ask for the running one.
    parent = _enclosing.get() or get_current_span()
    context = trace.set_span_in_context(parent) if parent else None
    return _provider.get_tracer(__name__).start_span(
        name,
        context=context,
        attributes={SpanAttributes.OPENINFERENCE_SPAN_KIND: kind, **(attributes or {})},
    )


def failed(span: Span, error: Exception) -> None:
    span.set_status(Status(StatusCode.ERROR, redacted(str(error))[:500]))


@contextmanager
def step(name: str, kind: str, attributes: Mapping[str, Any] | None = None) -> Iterator[Span]:
    span = start(name, kind, attributes)
    entered = _enclosing.set(span)
    try:
        yield span
    except Exception as error:
        failed(span, error)
        raise
    finally:
        _enclosing.reset(entered)
        span.end()


@contextmanager
def answer_step(answer_id: str) -> Iterator[Span]:
    """The step that stands for a whole Answer made without the graph, which makes its own."""
    named = {SpanAttributes.METADATA: json.dumps({"answer_id": answer_id})}
    with step("answer", "CHAIN", named) as span:
        yield span


@contextmanager
def root_span(name: str, **attributes: str) -> Iterator[str]:
    """Gathers what runs inside under one trace, and gives its id, or "" before setup."""
    if _provider is None:
        yield ""
        return
    tracer = _provider.get_tracer(__name__)
    kind = {SpanAttributes.OPENINFERENCE_SPAN_KIND: "CHAIN"}
    with tracer.start_as_current_span(name, attributes={**kind, **attributes}) as span:
        yield format(span.get_span_context().trace_id, "032x")


def _steps(spans: Sequence[ReadableSpan]) -> list[dict[str, Any]]:
    """The Answer's steps in the order they began, without the graph's own plumbing."""
    by_id = {span.get_span_context().span_id: span for span in spans}  # type: ignore[union-attr]
    kept = {number: span for number, span in by_id.items() if _is_step(span)}
    began = min((span.start_time or 0 for span in kept.values()), default=0)
    steps = []
    for span in sorted(kept.values(), key=lambda span: span.start_time or 0):
        above = span.parent.span_id if span.parent else None
        while above in by_id and above not in kept:
            parent = by_id[above].parent
            above = parent.span_id if parent else None
        attributes = span.attributes or {}
        line = _line(span)
        steps.append(
            {
                "span_id": line["span_id"],
                "parent_id": format(above, "016x") if above in kept else None,
                "name": span.name,
                "kind": str(line["kind"] or "CHAIN"),
                "started_ms": round(((span.start_time or 0) - began) / 1e6, 1),
                "ms": line["ms"],
                "model": line["model"],
                "prompt_tokens": line["prompt_tokens"],
                "completion_tokens": line["completion_tokens"],
                "evidence": attributes.get(EVIDENCE_COUNT),
                "detail": attributes.get(DETAIL),
                "input": _read(attributes.get(GIVEN)),
                "output": _read(attributes.get(MADE)),
                "error": redacted(line["error"]) if line["error"] else None,
            }
        )
    return steps


def _read(written: object) -> Any:
    return json.loads(written) if isinstance(written, str) else None


def _is_step(span: ReadableSpan) -> bool:
    kind = (span.attributes or {}).get(SpanAttributes.OPENINFERENCE_SPAN_KIND)
    return kind != "CHAIN" or span.name in STEPS or span.name.startswith("eval ")


class JsonLinesLog(SpanExporter):
    def __init__(self, path: Path) -> None:
        self._path, self._lock = path, threading.Lock()

    def export(self, spans: Sequence[ReadableSpan]) -> SpanExportResult:
        try:
            text = "".join(json.dumps(_line(span)) + "\n" for span in spans if _is_step(span))
            with self._lock:
                self._path.parent.mkdir(parents=True, exist_ok=True)
                if self._path.exists() and self._path.stat().st_size > LOG_BYTES:
                    self._path.replace(self._path.with_name(self._path.name + ".1"))
                with self._path.open("a") as file:
                    file.write(text)
        except OSError:
            log.warning("Could not write the trace log.", exc_info=True)
            return SpanExportResult.FAILURE
        return SpanExportResult.SUCCESS


def _line(span: ReadableSpan) -> dict[str, Any]:
    attributes = span.attributes or {}
    context = span.get_span_context()
    assert context and span.start_time and span.end_time
    line: dict[str, Any] = {
        "time": datetime.fromtimestamp(span.start_time / 1e9, UTC).isoformat(),
        "trace_id": format(context.trace_id, "032x"),
        "span_id": format(context.span_id, "016x"),
        "parent_id": format(span.parent.span_id, "016x") if span.parent else None,
        "step": span.name,
        "kind": attributes.get(SpanAttributes.OPENINFERENCE_SPAN_KIND),
        "ms": round((span.end_time - span.start_time) / 1e6, 1),
        "model": attributes.get(SpanAttributes.LLM_MODEL_NAME),
        "prompt_tokens": attributes.get(SpanAttributes.LLM_TOKEN_COUNT_PROMPT),
        "completion_tokens": attributes.get(SpanAttributes.LLM_TOKEN_COUNT_COMPLETION),
        "error": _error(span),
    }
    if answer_id := _metadata(attributes).get("answer_id"):
        line["answer_id"] = answer_id
    return line


def _error(span: ReadableSpan) -> str | None:
    if span.status.status_code != StatusCode.ERROR:
        return None
    # The first line only: a longer report may quote what a step read.
    return (span.status.description or "failed").split("\n", 1)[0][:300]


def _metadata(attributes: Mapping[str, Any]) -> dict[str, Any]:
    try:
        value = json.loads(str(attributes.get(SpanAttributes.METADATA, "{}")))
    except json.JSONDecodeError:
        return {}
    return value if isinstance(value, dict) else {}
