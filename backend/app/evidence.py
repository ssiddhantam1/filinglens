"""Evidence: the common shape for whatever supports an Answer (ADR 0001)."""

import uuid
from dataclasses import dataclass
from typing import Literal


@dataclass(frozen=True)
class Figure:
    column: str
    value: str  # exactly as printed
    unit: str  # "millions", "%", or "" when the Filing does not say


@dataclass(frozen=True)
class SourceLocation:
    filing_id: uuid.UUID
    filing_name: str
    page: int
    bbox: tuple[float, float, float, float]
    row: str | None = None  # the row's label, for table rows


@dataclass(frozen=True)
class Evidence:
    kind: Literal["passage", "table_row"]
    text: str
    location: SourceLocation
    chunk_id: uuid.UUID
    figures: tuple[Figure, ...] = ()
    caption: str = ""  # of the table a row comes from
