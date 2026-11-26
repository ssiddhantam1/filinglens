"""Turns parsed blocks into Chunks of about 500 tokens, each from a single page."""

import re
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, replace

from app.ingestion.blocks import BBox, Block, Table, TableBlock, TextBlock

MAX_TOKENS = 500
CAPTION_CHARS = 400
HEADING_CHARS = 100  # a first block this short is taken to be the page's heading


@dataclass(frozen=True)
class Chunk:
    text: str
    page: int
    bbox: BBox
    table: Table | None = None  # set on Table chunks only


def estimate_tokens(text: str) -> int:
    """Roughly four characters per token, close enough to keep within limits."""
    return -(-len(text) // 4)


def chunk_blocks(blocks: Sequence[Block]) -> list[Chunk]:
    chunks: list[Chunk] = []
    pending: Chunk | None = None
    for position, block in enumerate(blocks):
        if isinstance(block, TableBlock):
            if not block.caption:
                block = replace(block, caption=_introduction(blocks[:position], block.page))
            if pending:
                chunks.append(pending)
                pending = None
            chunks.extend(_table_chunks(block))
            continue
        for piece in _split(block.text):
            if pending and pending.page == block.page:
                joined = f"{pending.text}\n\n{piece}"
                if estimate_tokens(joined) <= MAX_TOKENS:
                    pending = Chunk(joined, block.page, _union(pending.bbox, block.bbox))
                    continue
            if pending:
                chunks.append(pending)
            pending = Chunk(piece, block.page, block.bbox)
    if pending:
        chunks.append(pending)
    return chunks


def _introduction(earlier: Sequence[Block], page: int) -> str:
    """The text that says what a table is about, when it has no caption of its own.

    A table of figures rarely names its company or years, so without this it cannot be
    found. Takes the page's heading and as much of the nearest text above as fits.
    """
    above = [
        " ".join(block.text.split())
        for block in earlier
        if isinstance(block, TextBlock) and block.page == page
    ]
    if not above:
        return ""
    heading = above.pop(0) if len(above) > 1 and len(above[0]) <= HEADING_CHARS else ""
    nearest = " ".join(above)
    room = CAPTION_CHARS - len(heading) - 1
    if len(nearest) > room:
        nearest = nearest[-room:].split(" ", 1)[-1]  # start on a whole word
    return f"{heading} {nearest}".strip()


def _table_chunks(block: TableBlock) -> Iterable[Chunk]:
    """One Chunk per table, or several, each repeating the caption and column headings.

    A single row too long for a Chunk is kept whole.
    """
    lines = [_row(block.header), _row(["---"] * len(block.header))]
    head = "\n".join(lines)
    if block.caption:
        head = f"{block.caption}\n\n{head}"

    def chunk(rows: list[tuple[str, ...]]) -> Chunk:
        text = "\n".join([head, *map(_row, rows)])
        return Chunk(text, block.page, block.bbox, Table(block.header, tuple(rows), block.caption))

    rows: list[tuple[str, ...]] = []
    for row in block.rows:
        if rows and estimate_tokens(chunk([*rows, row]).text) > MAX_TOKENS:
            yield chunk(rows)
            rows = []
        rows.append(row)
    yield chunk(rows)


def _row(cells: Sequence[str]) -> str:
    escaped = (" ".join(cell.split()).replace("|", "\\|") for cell in cells)
    return f"| {' | '.join(escaped)} |"


def _split(text: str) -> Iterable[str]:
    """Cuts text that is too long for one Chunk, between sentences where possible."""
    if estimate_tokens(text) <= MAX_TOKENS:
        yield text
        return
    current = ""
    for sentence in re.split(r"(?<=[.!?])\s+", text):
        fits = estimate_tokens(sentence) <= MAX_TOKENS
        for part in [sentence] if fits else sentence.split():
            joined = f"{current} {part}" if current else part
            if current and estimate_tokens(joined) > MAX_TOKENS:
                yield current
                current = part
            else:
                current = joined
    if current:
        yield current


def _union(a: BBox, b: BBox) -> BBox:
    return (min(a[0], b[0]), min(a[1], b[1]), max(a[2], b[2]), max(a[3], b[3]))
