"""What a parser reads out of a Filing."""

from dataclasses import dataclass

# (left, top, right, bottom) in PDF points, measured from the page's top-left corner.
BBox = tuple[float, float, float, float]


@dataclass(frozen=True)
class TextBlock:
    text: str
    page: int
    bbox: BBox


@dataclass(frozen=True)
class Table:
    header: tuple[str, ...]
    rows: tuple[tuple[str, ...], ...]
    caption: str = ""


@dataclass(frozen=True, kw_only=True)
class TableBlock(Table):
    page: int
    bbox: BBox


Block = TextBlock | TableBlock
