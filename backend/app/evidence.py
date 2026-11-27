"""Evidence: the common shape for whatever supports an Answer (ADR 0001)."""

import uuid
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Literal


@dataclass(frozen=True)
class Figure:
    column: str
    value: str  # exactly as printed
    unit: str  # "millions", "%", "USD", or "" when the source does not say


@dataclass(frozen=True)
class FilingLocation:
    filing_id: uuid.UUID
    filing_name: str
    page: int
    bbox: tuple[float, float, float, float]
    row: str | None = None  # the row's label, for table rows


@dataclass(frozen=True)
class QueryLocation:
    dataset: str
    query: str  # the SQL that produced the row
    row: int  # its position in the result, from 1
    url: str | None = None  # the filing the figures were taken from


@dataclass(frozen=True)
class WebLocation:
    url: str
    title: str


SourceLocation = FilingLocation | QueryLocation | WebLocation


@dataclass(frozen=True)
class Evidence:
    kind: Literal["passage", "table_row", "query_row", "web"]
    text: str
    location: SourceLocation
    chunk_id: uuid.UUID | None = None  # for Evidence from a Filing
    figures: tuple[Figure, ...] = ()
    caption: str = ""  # of the table a row comes from


def from_stored(
    kind: Any,
    text: str,
    location: Mapping[str, Any],
    figures: Sequence[Mapping[str, str]],
    chunk_id: str | None = None,
    caption: str = "",
) -> Evidence:
    """Evidence read back from the JSON it was saved as."""
    held = dict(location)
    place: SourceLocation
    if "filing_id" in held:
        place = FilingLocation(**held)
    elif "query" in held:
        place = QueryLocation(**held)
    else:
        place = WebLocation(**held)
    return Evidence(
        kind,
        text,
        place,
        uuid.UUID(chunk_id) if chunk_id else None,
        tuple(Figure(**figure) for figure in figures),
        caption,
    )
