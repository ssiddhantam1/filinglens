"""The agent: a LangGraph graph from a Question to a checked Answer.

route -> search -> grade -> [search the Filings again, then SEC data, then the web]
      -> write -> check -> [write once more]

With the agent off it is the plain path: search the Filings, then write.
Every step the analyst sees is emitted by `_step`.
"""

import logging
import re
import uuid
from collections.abc import Sequence
from dataclasses import asdict, dataclass, field, replace
from itertools import zip_longest
from typing import Any, TypedDict

from langgraph.config import get_stream_writer
from langgraph.graph import END, START, StateGraph

from app import tracing
from app.answering import judge
from app.answering.citations import resolve_citations
from app.answering.now import asks_about_now
from app.answering.prompt import build_prompt
from app.core.config import Settings
from app.evidence import Evidence, FilingLocation, QueryLocation
from app.number_check import CheckedFigure, check_figures
from app.providers.base import ChatMessage, ProviderError
from app.providers.factory import Providers
from app.retrieval.retrieval import Retrieval
from app.tablequery.query import QueryFailed, TableQuery
from app.web_search import web_evidence

log = logging.getLogger(__name__)

NO_EVIDENCE = "I don't know. I found nothing about this in your Filings."
NOTHING_ANYWHERE = "I don't know. I found no evidence about this."
DIRECT = """\
You are FilingLens, a research assistant that answers questions about public companies \
from filings, SEC financial data and the web, citing its sources. Reply in a sentence or \
two to the greeting or question about yourself. State no facts about any company and give \
no investment advice."""

ABOUT = "I research public companies from their filings and cite my sources. Ask me about one."

NAMES = {"filings": "your Filings", "table": "SEC financial data", "web": "the web"}


@dataclass(frozen=True)
class Draft:
    content: str
    cited: list[int]
    figures: list[CheckedFigure] = field(default_factory=list)
    unsupported: list[str] = field(default_factory=list)
    uncited: bool = False

    @property
    def problems(self) -> int:
        unmatched = sum(f.status == "unverified" for f in self.figures)
        return unmatched + len(self.unsupported) + self.uncited


class State(TypedDict, total=False):
    question: str
    user_id: uuid.UUID
    routes: list[str]
    found: dict[str, list[Evidence]]  # by the source searched
    reranked: bool
    sufficient: bool
    search: str  # better search words, from grading
    searched_again: bool
    skipped: list[str]  # sources and checks that failed and were passed over
    evidence: list[Evidence]  # what the model was given, in marker order
    messages: list[ChatMessage]
    draft: Draft
    first_draft: Draft


class Agent:
    def __init__(self, retrieval: Retrieval, providers: Providers, settings: Settings) -> None:
        self._retrieval, self._providers, self._settings = retrieval, providers, settings
        self._table = TableQuery(settings.sec_database, providers.sql_chat)
        graph = StateGraph(State)
        graph.add_node("route", self._route)
        graph.add_node("search", self._search)
        graph.add_node("grade", self._grade)
        graph.add_node("search_again", self._search_again)
        graph.add_node("table", self._try_table)
        graph.add_node("web", self._web)
        graph.add_node("write", self._write)
        graph.add_node("check", self._check)
        graph.add_node("direct", self._direct)
        graph.add_edge(START, "route")
        graph.add_conditional_edges(
            "route", lambda s: "direct" if s["routes"] == ["direct"] else "search"
        )
        graph.add_edge("search", "grade")
        graph.add_conditional_edges("grade", self._after_grading)
        graph.add_edge("search_again", "grade")
        graph.add_edge("table", "grade")
        graph.add_edge("web", "write")
        graph.add_edge("write", "check")
        graph.add_conditional_edges("check", self._after_checking)
        graph.add_edge("direct", END)
        self.graph = graph.compile()

    # Nodes

    def _route(self, state: State) -> State:
        chosen = self._choose_routes(state)
        routes = chosen["routes"]
        # Filings cannot say how things stand today. Judged from the words, so that it also
        # holds when the router is unavailable or misses it.
        present = (
            routes != ["direct"]
            and "web" in self._available()
            and asks_about_now(state["question"])
        )
        if present:
            chosen["routes"] = [*[r for r in routes if r != "web"], "web"]
        why = "the router model's choice (its reply is in the model call below)"
        if not self._settings.agent or self._available() == ["filings"]:
            why = "only your Filings can be searched, so nothing was asked"
        elif "routing" in chosen["skipped"]:
            why = "routing failed, so your Filings were chosen"
        if present and "web" not in routes:
            why += "; the web was added because the Question asks how things stand today"
        tracing.note(
            tracing.current(),
            given={"question": state["question"], "sources available": self._available()},
            made={"routes": chosen["routes"], "reason": why},
        )
        return chosen

    def _choose_routes(self, state: State) -> State:
        start: State = {"found": {}, "skipped": [], "reranked": False, "searched_again": False}
        available = self._available()
        if not self._settings.agent or available == ["filings"]:
            return {**start, "routes": ["filings"]}
        _step("route", "Choosing where to look")
        try:
            routes = judge.route(
                self._providers.small_chat,
                state["question"],
                available,
                self._retrieval.filing_names(state["user_id"]),
            )
        except ProviderError as error:
            log.warning("Routing skipped: %s", error)
            return {**start, "routes": ["filings"], "skipped": ["routing"]}
        return {**start, "routes": routes}

    def _search(self, state: State) -> State:
        _step("search", f"Searching {_listed(state['routes'])}")
        update: State = {"found": dict(state["found"]), "skipped": list(state["skipped"])}
        for source in state["routes"]:
            self._gather(source, state["question"], state, update)
        _searched(state["routes"], state["question"], update)
        return update

    def _grade(self, state: State) -> State:
        evidence = _ordered(state["found"])
        given = {"question": state["question"], "evidence": _shown(evidence)}
        tracing.note(tracing.current(), given=given)
        if not (self._settings.agent and self._settings.grading):
            _graded(True, "", "grading is off, so the evidence was taken as enough")
            return {"sufficient": True}
        if not evidence:
            _graded(False, "", "there is no evidence yet, so nothing was asked")
            return {"sufficient": False, "search": ""}
        _step("grade", "Checking whether the evidence is enough")
        try:
            grade = judge.grade(self._providers.small_chat, state["question"], evidence)
        except ProviderError as error:
            log.warning("Grading skipped: %s", error)
            _graded(True, "", "grading failed, so the evidence was taken as enough")
            return {"sufficient": True, "skipped": [*state["skipped"], "grading"]}
        reason = "the grader model's decision (its reply is in the model call below)"
        _graded(grade.sufficient, grade.search, reason)
        return {"sufficient": grade.sufficient, "search": grade.search}

    def _after_grading(self, state: State) -> str:
        if state["sufficient"]:
            return "write"
        if self._next_search(state):
            return "search_again"
        untried = [name for name in self._available() if name not in state["found"]]
        for source in ("table", "web"):
            if source in untried:
                return source
        return "write"

    def _next_search(self, state: State) -> bool:
        """Whether the Filings are still worth another look."""
        if state["searched_again"]:
            return False
        return "filings" not in state["found"] or bool(state.get("search"))

    def _search_again(self, state: State) -> State:
        _step("search_again", "Searching your Filings again")
        update: State = {
            "found": dict(state["found"]),
            "skipped": list(state["skipped"]),
            "searched_again": True,
        }
        words = state.get("search") or state["question"]
        self._gather("filings", words, state, update)
        _searched(["filings"], words, update)
        return update

    def _try_table(self, state: State) -> State:
        _step("table", "Looking in SEC financial data")
        update: State = {"found": dict(state["found"]), "skipped": list(state["skipped"])}
        # The Question itself: the grader's search words are written for the Filings.
        self._gather("table", state["question"], state, update)
        _searched(["table"], state["question"], update)
        return update

    def _web(self, state: State) -> State:
        _step("web", "Searching the web")
        update: State = {"found": dict(state["found"]), "skipped": list(state["skipped"])}
        words = state.get("search") or state["question"]
        self._gather("web", words, state, update)
        _searched(["web"], words, update)
        return update

    def _write(self, state: State) -> State:
        first = state.get("draft")
        if first is None:
            messages, evidence = build_prompt(
                state["question"], _ordered(state["found"]), self._settings.max_prompt_tokens
            )
            count = len(evidence)
            _step("write", f"Writing the answer from {count} pieces of evidence")
        else:
            evidence = state["evidence"]
            messages = [
                *state["messages"],
                {"role": "assistant", "content": first.content[:1500]},
                {"role": "user", "content": _feedback(first)},
            ]
            _step("rewrite", "Rewriting to fix what could not be confirmed")
            _emit("generating", {"delta": "", "restart": True})
        update: State = {"evidence": evidence}
        if first is None:
            update["messages"] = messages
        tracing.note(
            tracing.current(), given={"prompt": messages, "evidence given": _shown(evidence)}
        )
        if not evidence:
            nothing = NOTHING_ANYWHERE if self._settings.agent else NO_EVIDENCE
            made = {"answer": nothing, "reason": "no evidence, so no model was asked"}
            tracing.note(tracing.current(), made=made)
            return {**update, "draft": Draft(nothing, [])}
        pieces = []
        try:
            for piece in self._providers.chat.stream(messages):
                pieces.append(piece)
                _emit("generating", {"delta": piece})
        except ProviderError as error:
            if first is None:
                raise
            # The first Answer still stands, with its flags.
            log.warning("Rewrite skipped: %s", error)
            made = {"answer": first.content, "reason": "the rewrite failed, so the first stands"}
            tracing.note(tracing.current(), made=made)
            return {"draft": first, "skipped": [*state["skipped"], "rewrite"]}
        content, cited = resolve_citations("".join(pieces), len(evidence))
        written = {"streamed answer": "".join(pieces), "answer": content, "cited": cited}
        tracing.note(tracing.current(), made=written)
        if first is not None:
            update["first_draft"] = first
        return {**update, "draft": Draft(content, cited)}

    def _check(self, state: State) -> State:
        draft, evidence = state["draft"], state["evidence"]
        given = {"answer": draft.content, "cited": draft.cited}
        tracing.note(tracing.current(), given=given)
        if not (self._settings.agent and self._settings.verification and evidence):
            reason = "nothing was checked: checks are off, or there is no evidence"
            tracing.note(tracing.current(), made={"outcome": reason})
            return {}
        if "rewrite" in state["skipped"]:
            tracing.note(tracing.current(), made={"outcome": "the first Answer keeps its checks"})
            return {}
        _step("check", "Checking figures and sources")
        skipped = list(state["skipped"])
        with tracing.step("number check", "TOOL") as span:
            tracing.note(span, given={**given, "question": state["question"]})
            figures = check_figures(draft.content, evidence, state["question"])
            span.set_attribute(tracing.DETAIL, _counted(figures))
            tracing.note(span, made={"figures": [asdict(figure) for figure in figures]})
        admits = bool(_UNKNOWN.search(draft.content))
        unsupported: list[str] = []
        if draft.cited:
            cited = [(n, evidence[n - 1]) for n in draft.cited]
            try:
                unsupported = judge.unsupported_claims(
                    self._providers.small_chat, state["question"], draft.content, cited
                )
            except ProviderError as error:
                log.warning("Verification skipped: %s", error)
                skipped.append("verification")
        checked = replace(
            draft,
            figures=figures,
            unsupported=unsupported,
            uncited=not draft.cited and not admits,
        )
        first = state.get("first_draft")
        if first is not None:
            unconfirmed = first.unsupported and "verification" in skipped[len(state["skipped"]) :]
            if unconfirmed or first.problems < checked.problems:
                checked = first  # the rewrite is worse, or cannot be shown to be better
        if first is None:
            outcome = "write again" if checked.problems else "accept the answer"
        else:
            outcome = "keep the first answer" if checked is first else "keep the rewrite"
        tracing.note(
            tracing.current(),
            made={
                "figures": [f"{figure.text}: {figure.status}" for figure in checked.figures],
                "unsupported claims": checked.unsupported,
                "cites nothing": checked.uncited,
                "outcome": outcome,
            },
        )
        return {"draft": checked, "skipped": skipped}

    def _after_checking(self, state: State) -> str:
        rewritten = "first_draft" in state or "rewrite" in state["skipped"]
        return "write" if state["draft"].problems and not rewritten else END

    def _direct(self, state: State) -> State:
        _step("write", "Writing a reply")
        messages: list[ChatMessage] = [
            {"role": "system", "content": DIRECT},
            {"role": "user", "content": state["question"]},
        ]
        pieces = []
        skipped = list(state["skipped"])
        tracing.note(tracing.current(), given={"prompt": messages})
        try:
            for piece in self._providers.small_chat.stream(messages):
                pieces.append(piece)
                _emit("generating", {"delta": piece})
        except ProviderError as error:
            log.warning("Direct reply replaced: %s", error)
            skipped.append("direct")
            pieces = [ABOUT]
        content, _ = resolve_citations("".join(pieces), 0)
        tracing.note(tracing.current(), made={"answer": content})
        return {"draft": Draft(content, []), "evidence": [], "skipped": skipped}

    # Searching

    def _available(self) -> list[str]:
        settings = self._settings
        sources = ["filings"]
        if settings.agent and settings.table_query and self._table.available:
            sources.append("table")
        if settings.agent and settings.web_search:
            sources.append("web")
        return sources

    def _gather(self, source: str, words: str, state: State, update: State) -> None:
        """Adds what one source finds. Only the Filings are essential."""
        found = update["found"]
        if source == "filings":
            try:
                k = self._settings.retrieval_k
                retrieved = self._retrieval.retrieve(words, state["user_id"], k)
            except ProviderError as error:
                if not found and not state["found"] and state["routes"] == ["filings"]:
                    if not state["searched_again"]:
                        raise  # with nothing else to answer from
                log.warning("Retrieval skipped: %s", error)
                found.setdefault(source, [])
                update["skipped"].append(source)
                return
            found[source] = _merged(found.get(source, []), retrieved.evidence)
            update["reranked"] = retrieved.strength.reranked
            return
        try:
            if source == "table":
                found[source] = self._table.ask(words)
            else:
                results = self._settings.web_results
                found[source] = web_evidence(self._providers.web, words, results)
        except QueryFailed as error:
            log.warning("No table query worked: %s", error)
            found[source] = []
            update["skipped"].append("table_query")
        except Exception:  # an extra source never fails the Answer (ADR 0006)
            log.warning("Searching %s failed", NAMES[source], exc_info=True)
            found[source] = []
            update["skipped"].append(source)


_UNKNOWN = re.compile(r"\b(?:don't|do not|cannot|can't) (?:know|determine|answer)\b", re.IGNORECASE)


def _shown(evidence: Sequence[Evidence]) -> list[dict[str, object]]:
    """Evidence as a trace lists it: its number, where it is from and how it begins."""
    listed: list[dict[str, object]] = []
    for number, item in enumerate(evidence, start=1):
        place = item.location
        if isinstance(place, FilingLocation):
            origin = f"{place.filing_name}, page {place.page}"
        elif isinstance(place, QueryLocation):
            origin = f"{place.dataset}, row {place.row}"
        else:
            origin = place.url
        text = " ".join(item.text.split())[:200]
        listed.append({"n": number, "kind": item.kind, "from": origin, "text": text})
    return listed


def _searched(sources: Sequence[str], words: str, update: State) -> None:
    found = {NAMES[s]: _shown(update["found"].get(s, [])) for s in sources if s in NAMES}
    made = {"found": found, "passed over": update["skipped"]}
    tracing.note(tracing.current(), given={"search words": words}, made=made)


def _graded(sufficient: bool, search: str, reason: str) -> None:
    made = {"sufficient": sufficient, "better search words": search, "reason": reason}
    tracing.note(tracing.current(), made=made)


def _counted(figures: Sequence[CheckedFigure]) -> str:
    """Such as "2 verified, 1 unverified"."""
    statuses = [figure.status for figure in figures]
    order = ("verified", "calculated", "web", "unverified")
    return ", ".join(f"{statuses.count(s)} {s}" for s in order if s in statuses) or "no figures"


def _step(step: str, message: str) -> None:
    _emit("step", {"step": step, "message": message})


def _emit(type_: str, data: dict[str, Any]) -> None:
    get_stream_writer()((type_, data))


def _listed(routes: Sequence[str]) -> str:
    names = [NAMES[route] for route in routes]
    return " and ".join([", ".join(names[:-1]), names[-1]] if len(names) > 1 else names)


def _ordered(found: dict[str, list[Evidence]]) -> list[Evidence]:
    # The short sources go first, so long Filing text cannot push them out of the prompt.
    return [item for source in ("table", "web", "filings") for item in found.get(source, [])]


def _merged(old: list[Evidence], new: list[Evidence]) -> list[Evidence]:
    """Two searches' Evidence, taking Chunks from each in turn, without repeats."""

    def chunks(items: list[Evidence]) -> list[list[Evidence]]:
        grouped: dict[uuid.UUID | None, list[Evidence]] = {}
        for item in items:
            grouped.setdefault(item.chunk_id, []).append(item)
        return list(grouped.values())

    merged: dict[uuid.UUID | None, list[Evidence]] = {}
    for pair in zip_longest(chunks(old), chunks(new)):
        for group in pair:
            if group:
                merged.setdefault(group[0].chunk_id, group)
    return [item for group in merged.values() for item in group]


def _feedback(draft: Draft) -> str:
    problems = []
    unmatched = [f.text for f in draft.figures if f.status == "unverified"]
    if unmatched:
        problems.append(
            f"These figures do not appear in the evidence you cited: {', '.join(unmatched[:10])}. "
            "Correct any copied wrongly or cited to the wrong evidence. For a figure you "
            "calculated, show the calculation using cited figures."
        )
    if draft.unsupported:
        problems.append("These claims are not supported: " + "; ".join(draft.unsupported))
    if draft.uncited:
        problems.append("Cite the evidence for each claim as [1], [2] and so on.")
    return " ".join([*problems, "Rewrite the whole answer. Do not mention this check."])
