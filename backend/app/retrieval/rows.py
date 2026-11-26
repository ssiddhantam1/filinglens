"""Turns a stored Chunk into Evidence."""

import re

from app.db.models import ChunkRecord
from app.evidence import Evidence, Figure, FilingLocation

_SCALE = re.compile(r"\b(thousand|million|billion)s?\b", re.IGNORECASE)
# A caption may be running text, where only "in millions" states the table's scale.
_CAPTION_SCALE = re.compile(r"\(\s*(?:\$\s*)?in (thousand|million|billion)s?\b", re.IGNORECASE)
# Figures the table's scale does not apply to: per-share amounts and counts.
_UNSCALED = re.compile(r"per share|\bshares\b|\bnumber of\b|\bratio\b", re.IGNORECASE)
_YEAR = re.compile(r"^(19|20)\d\d$")
_NUMBER = re.compile(r"^[($€£\s-]*\d[\d,.\s]*[)%\s]*$")


def evidence_from(chunk: ChunkRecord) -> list[Evidence]:
    """One passage, or one piece of Evidence for each row of a Table chunk."""

    def location(row: str | None = None) -> FilingLocation:
        left, top, right, bottom = chunk.bbox
        return FilingLocation(
            chunk.filing_id, chunk.filing.name, chunk.page, (left, top, right, bottom), row
        )

    table = chunk.table_data
    if not table or not table["rows"]:
        return [Evidence("passage", chunk.text, location(), chunk.id)]

    caption, header = table["caption"], table["header"]
    scale = _SCALE.search(" ".join(header)) or _CAPTION_SCALE.search(caption)
    unit = f"{scale.group(1).lower()}s" if scale else ""
    found = []
    for row in table["rows"]:
        cells = [(column, value) for column, value in zip(header, row, strict=False) if value]
        parts = [f"{column}: {value}" if column else value for column, value in cells]
        # The first cell names the row, unless its column has a heading and it is a number.
        labelled = bool(row) and (
            not header[0] or not _NUMBER.match(row[0]) or bool(_YEAR.match(row[0]))
        )
        label = row[0] if labelled else ""
        figures = tuple(
            Figure(column, value, _unit(value, f"{label} {column}", unit))
            for column, value in list(zip(header, row, strict=False))[int(labelled) :]
            if _NUMBER.match(value)
        )
        text = " | ".join([caption, *parts] if caption else parts)
        found.append(
            Evidence(
                "table_row",
                text,
                location(row[0] if labelled else None),
                chunk.id,
                figures,
                caption,
            )
        )
    return found


def _unit(value: str, described_by: str, table_unit: str) -> str:
    if "%" in value:
        return "%"
    return "" if _UNSCALED.search(described_by) else table_unit
