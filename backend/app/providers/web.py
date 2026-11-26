"""Web search through DuckDuckGo-style engines, via the ddgs package."""

from collections.abc import Callable
from typing import Any

from ddgs import DDGS
from ddgs.exceptions import DDGSException

from app.providers.base import ProviderError, WebResult


class DdgsSearcher:
    def __init__(self, client: Callable[[], Any] = lambda: DDGS(timeout=10)) -> None:
        self._client = client

    def search(self, query: str, max_results: int) -> list[WebResult]:
        try:
            found = self._client().text(query, max_results=max_results)
        except DDGSException as error:  # also raised when there are no results
            raise ProviderError("Web search could not be reached.") from error
        return [
            WebResult(str(r.get("title", "")), str(r.get("href", "")), str(r.get("body", "")))
            for r in found
        ]
