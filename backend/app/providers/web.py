"""Web search through DuckDuckGo-style engines, via the ddgs package."""

from collections.abc import Callable
from dataclasses import asdict
from typing import Any

from ddgs import DDGS
from ddgs.exceptions import DDGSException

from app import tracing
from app.providers.base import ProviderError, WebResult

ATTEMPTS = 3


class DdgsSearcher:
    def __init__(self, client: Callable[[], Any] = lambda: DDGS(timeout=10)) -> None:
        self._client = client

    def search(self, query: str, max_results: int) -> list[WebResult]:
        with tracing.step("web search", "TOOL") as span:
            tracing.note(span, given={"search terms": query, "max results": max_results})
            found = self._search(query, max_results)
            span.set_attribute(tracing.EVIDENCE_COUNT, len(found))
            span.set_attribute(tracing.DETAIL, tracing.redacted(query[:300]))
            tracing.note(span, made={"results": [asdict(result) for result in found]})
            return found

    def _search(self, query: str, max_results: int) -> list[WebResult]:
        # Each try asks a different mix of engines, and any one of them may refuse us.
        for attempt in range(ATTEMPTS):
            try:
                found = self._client().text(query, max_results=max_results)
                break
            except DDGSException as error:  # also raised when there are no results
                if attempt == ATTEMPTS - 1:
                    raise ProviderError("Web search found nothing or was refused.") from error
        return [
            WebResult(str(r.get("title", "")), str(r.get("href", "")), str(r.get("body", "")))
            for r in found
        ]
