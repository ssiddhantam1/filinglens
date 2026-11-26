from pathlib import Path
from typing import Protocol

from app.ingestion.blocks import Block


class ParseError(Exception):
    """The Filing cannot be read. The message is shown to the analyst."""


class Parser(Protocol):
    def parse(self, path: Path) -> list[Block]:
        """Returns the Filing's text and table blocks in reading order."""
        ...
