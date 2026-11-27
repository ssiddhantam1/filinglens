"""The interfaces our code uses to reach models. Adapters hide limits (ADR 0004)."""

from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from typing import Protocol, TypedDict


class ProviderError(Exception):
    """A Provider could not do the work. The message is safe to show the analyst."""


RATE_LIMITED = (
    "The AI models are rate limited right now, as the free usage limit may be used up. "
    "Please try again later."
)


BUSY = "The AI models are busy right now. Please try again later."


class BudgetExhausted(ProviderError):
    """Today's free Budget is used up."""


class Embedder(Protocol):
    def embed(self, texts: Sequence[str]) -> list[list[float]]:
        """One vector per text, in order."""
        ...


class Reranker(Protocol):
    def rerank(self, question: str, texts: Sequence[str]) -> list[float]:
        """One relevance score per text, in order. Higher is better."""
        ...


class ChatMessage(TypedDict):
    role: str
    content: str


class ChatModel(Protocol):
    def stream(self, messages: Sequence[ChatMessage]) -> Iterator[str]:
        """The reply, piece by piece."""
        ...


@dataclass(frozen=True)
class WebResult:
    title: str
    url: str
    text: str


class WebSearcher(Protocol):
    def search(self, query: str, max_results: int) -> list[WebResult]:
        """Results from the public web, best first. Their text is untrusted."""
        ...
