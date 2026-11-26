from collections.abc import Sequence
from pathlib import Path

from app.ingestion.blocks import Block, TextBlock
from app.ingestion.parser import ParseError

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
