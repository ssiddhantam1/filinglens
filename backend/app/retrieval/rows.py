"""Turns a stored Chunk into Evidence."""

import re

from app.db.models import ChunkRecord
from app.evidence import Evidence, Figure, SourceLocation

_SCALE = re.compile(r"\b(thousands|millions|billions)\b", re.IGNORECASE)
_NUMBER = re.compile(r"^[($€£\s-]*\d[\d,.\s]*[)%\s]*$")


def evidence_from(chunk: ChunkRecord) -> list[Evidence]:
    """One passage, or one piece of Evidence for each row of a Table chunk."""

    def location(row: str | None = None) -> SourceLocation:
        left, top, right, bottom = chunk.bbox
        return SourceLocation(
            chunk.filing_id, chunk.filing.name, chunk.page, (left, top, right, bottom), row
        )

    table = chunk.table_data
    if not table or not table["rows"]:
        return [Evidence("passage", chunk.text, location(), chunk.id)]

    caption, header = table["caption"], table["header"]
    scale = _SCALE.search(" ".join([caption, *header]))
    unit = scale.group(1).lower() if scale else ""
    found = []
    for row in table["rows"]:
        cells = [(column, value) for column, value in zip(header, row, strict=False) if value]
        parts = [f"{column}: {value}" if column else value for column, value in cells]
        figures = tuple(
            Figure(column, value, "%" if "%" in value else unit)
            for index, (column, value) in enumerate(zip(header, row, strict=False))
            if index and _NUMBER.match(value)
        )
        text = " | ".join([caption, *parts] if caption else parts)
        found.append(
            Evidence(
                "table_row", text, location(row[0] if row else None), chunk.id, figures, caption
            )
        )
    return found
