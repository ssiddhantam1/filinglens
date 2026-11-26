import hashlib
import re
from collections.abc import Iterator, Sequence
from pathlib import Path
from typing import Any

from app.ingestion.blocks import Block, TextBlock
from app.ingestion.parser import ParseError
from app.providers.base import BudgetExhausted, ChatMessage, ProviderError
from app.providers.factory import Providers

PDF_BYTES = b"%PDF-1.7 fake filing"


class FakeParser:
    def __init__(self, blocks: Sequence[Block] | None = None, error: str | None = None) -> None:
        self.blocks = list(blocks or [TextBlock("Net sales rose.", page=1, bbox=(1, 2, 3, 4))])
        self.error = error

    def parse(self, path: Path) -> list[Block]:
        assert path.read_bytes().startswith(b"%PDF-")
        if self.error:
            raise ParseError(self.error)
        return self.blocks


def words(text: str) -> list[str]:
    return re.findall(r"[a-z0-9]+", text.lower())


class FakeEmbedder:
    """Texts sharing words get similar vectors. Remembers what it was asked to embed."""

    def __init__(self, fail_after: int | None = None) -> None:
        self.embedded: list[str] = []
        self.fail_after = fail_after

    def embed(self, texts: Sequence[str]) -> list[list[float]]:
        if self.fail_after is not None and len(self.embedded) >= self.fail_after:
            raise BudgetExhausted("Today's free budget is used up.")
        self.embedded.extend(texts)
        vectors = []
        for text in texts:
            vector = [0.0] * 256
            vector[0] = 0.01  # never all zeros
            for word in words(text):
                vector[1 + int(hashlib.md5(word.encode()).hexdigest(), 16) % 255] += 1
            norm = sum(v * v for v in vector) ** 0.5
            vectors.append([v / norm for v in vector])
        return vectors


class FakeReranker:
    """Scores a text by the share of the Question's words it contains."""

    def __init__(self, error: ProviderError | None = None) -> None:
        self.error = error
        self.calls = 0

    def rerank(self, question: str, texts: Sequence[str]) -> list[float]:
        self.calls += 1
        if self.error:
            raise self.error
        wanted = set(words(question))
        return [len(wanted & set(words(text))) / len(wanted) for text in texts]


class FakeChat:
    def __init__(self, *pieces: str, error: ProviderError | None = None) -> None:
        self.pieces = pieces or ("Net sales rose ", "[1].")
        self.error = error
        self.calls: list[list[ChatMessage]] = []

    def stream(self, messages: Sequence[ChatMessage]) -> Iterator[str]:
        self.calls.append(list(messages))
        yield from self.pieces
        if self.error:
            raise self.error


def fake_providers(**overrides: Any) -> Providers:
    parts: dict[str, Any] = {
        "embedder": FakeEmbedder(),
        "reranker": FakeReranker(),
        "chat": FakeChat(),
    }
    return Providers(**{**parts, **overrides})
