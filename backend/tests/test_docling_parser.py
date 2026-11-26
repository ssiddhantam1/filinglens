"""Runs the real Docling models on a small generated Filing."""

import pytest
from reportlab.lib import colors
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import PageBreak, Paragraph, SimpleDocTemplate, Table, TableStyle

from app.ingestion.blocks import TableBlock, TextBlock
from app.ingestion.docling_parser import DoclingParser
from app.ingestion.parser import ParseError

pytestmark = pytest.mark.slow


@pytest.fixture(scope="module")
def parser() -> DoclingParser:
    return DoclingParser()


@pytest.fixture(scope="module")
def blocks(parser, tmp_path_factory):
    path = tmp_path_factory.mktemp("filing") / "filing.pdf"
    style = getSampleStyleSheet()["BodyText"]
    table = Table(
        [
            ["Segment", "2018", "2019"],
            ["Hardware", "1,200", "1,450"],
            ["Services", "800", "975"],
            ["Total", "2,000", "2,425"],
        ],
        colWidths=[150, 80, 80],
        style=TableStyle([("GRID", (0, 0), (-1, -1), 0.5, colors.black)]),
    )
    SimpleDocTemplate(str(path), pagesize=letter).build(
        [
            Paragraph("Net sales rose because hardware demand was strong.", style),
            PageBreak(),
            table,
        ]
    )
    return parser.parse(path)


def test_text_comes_with_its_page_and_a_box_measured_from_the_top_left(blocks):
    [block] = [b for b in blocks if isinstance(b, TextBlock) and "hardware demand" in b.text]

    left, top, right, bottom = block.bbox
    assert block.page == 1
    assert 0 < left < right < 612
    assert 0 < top < bottom < 200  # near the top of a 792-point page


def test_a_table_comes_with_its_headings_rows_and_page(blocks):
    [table] = [b for b in blocks if isinstance(b, TableBlock)]

    assert table.page == 2
    assert table.header == ("Segment", "2018", "2019")
    assert table.rows[0] == ("Hardware", "1,200", "1,450")
    assert table.rows[-1] == ("Total", "2,000", "2,425")


def test_a_damaged_pdf_is_reported_as_unreadable(parser, tmp_path):
    path = tmp_path / "broken.pdf"
    path.write_bytes(b"%PDF-1.7 nothing here")

    with pytest.raises(ParseError):
        parser.parse(path)
