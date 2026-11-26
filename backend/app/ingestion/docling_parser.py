"""Reads Filings with Docling, which finds layout and table structure."""

from functools import cached_property
from pathlib import Path
from threading import Lock
from typing import Any

from app.ingestion.blocks import BBox, Block, TableBlock, TextBlock
from app.ingestion.parser import ParseError


class DoclingParser:
    """OCR is off: annual reports carry their own text. Models download on first use."""

    def __init__(self) -> None:
        # Ingestion jobs share the models, which are large, so Filings are read one at a time.
        self._lock = Lock()

    @cached_property
    def _converter(self) -> Any:
        # Imported here because loading Docling and PyTorch takes seconds.
        from docling.datamodel.base_models import InputFormat
        from docling.datamodel.pipeline_options import PdfPipelineOptions
        from docling.document_converter import DocumentConverter, PdfFormatOption

        options = PdfPipelineOptions(do_ocr=False)
        return DocumentConverter(
            format_options={InputFormat.PDF: PdfFormatOption(pipeline_options=options)}
        )

    def parse(self, path: Path) -> list[Block]:
        from docling.exceptions import ConversionError
        from docling_core.types.doc import TableItem, TextItem

        try:
            with self._lock:
                document = self._converter.convert(path).document
        except ConversionError as error:
            raise ParseError("The PDF could not be read. It may be damaged or locked.") from error

        blocks: list[Block] = []
        for item, _depth in document.iterate_items():
            if not isinstance(item, TextItem | TableItem) or not item.prov:
                continue
            page = item.prov[0].page_no
            box = item.prov[0].bbox.to_top_left_origin(document.pages[page].size.height)
            bbox: BBox = (box.l, box.t, box.r, box.b)
            if isinstance(item, TextItem):
                if item.text.strip():
                    blocks.append(TextBlock(item.text.strip(), page, bbox))
                continue
            grid = [tuple(cell.text.strip() for cell in row) for row in item.data.grid]
            if not grid:
                continue
            # Leading rows Docling marks as column headings; at least the first row.
            headings = 0
            for row in item.data.grid:
                if not any(cell.column_header for cell in row):
                    break
                headings += 1
            headings = max(headings, 1)
            header = tuple(
                " ".join(dict.fromkeys(part for part in column if part))
                for column in zip(*grid[:headings], strict=True)
            )
            blocks.append(
                TableBlock(
                    header=header,
                    rows=tuple(grid[headings:]),
                    caption=item.caption_text(document),
                    page=page,
                    bbox=bbox,
                )
            )
        return blocks
