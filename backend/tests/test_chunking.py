from app.ingestion.blocks import TableBlock, TextBlock
from app.ingestion.chunking import chunk_blocks, estimate_tokens


def text(words: int, page: int = 1, top: float = 0, word: str = "word") -> TextBlock:
    return TextBlock(text=" ".join([word] * words), page=page, bbox=(10, top, 200, top + 20))


def test_neighbouring_short_blocks_on_a_page_become_one_chunk_covering_both():
    chunks = chunk_blocks([text(10, top=0), text(10, top=50)])

    assert len(chunks) == 1
    assert chunks[0].page == 1
    assert chunks[0].bbox == (10, 0, 200, 70)
    assert chunks[0].text.count("word") == 20


def test_a_chunk_never_spans_two_pages():
    chunks = chunk_blocks([text(10, page=1), text(10, page=2)])

    assert [chunk.page for chunk in chunks] == [1, 2]


def test_chunks_stay_near_500_tokens():
    chunks = chunk_blocks([text(150, top=i * 30) for i in range(10)])

    assert len(chunks) > 1
    assert all(estimate_tokens(chunk.text) <= 500 for chunk in chunks)
    assert sum(chunk.text.count("word") for chunk in chunks) == 1500


def test_a_block_longer_than_a_chunk_is_split_between_sentences():
    sentence = "Revenue rose because demand was strong across every region we serve. "
    block = TextBlock(text=(sentence * 80).strip(), page=3, bbox=(1, 2, 3, 4))

    chunks = chunk_blocks([block])

    assert len(chunks) > 1
    assert all(estimate_tokens(chunk.text) <= 500 for chunk in chunks)
    assert all(chunk.text.endswith("serve.") for chunk in chunks)
    assert all((chunk.page, chunk.bbox) == (3, (1, 2, 3, 4)) for chunk in chunks)


def test_a_sentence_longer_than_a_chunk_is_still_split():
    chunks = chunk_blocks([text(2000)])

    assert all(estimate_tokens(chunk.text) <= 500 for chunk in chunks)
    assert sum(chunk.text.count("word") for chunk in chunks) == 2000


def table(rows: int, caption: str = "Revenue (in millions)") -> TableBlock:
    return TableBlock(
        header=("Segment", "2018", "2019"),
        rows=tuple((f"Segment {i}", f"{i},100", f"{i},200") for i in range(rows)),
        caption=caption,
        page=4,
        bbox=(5, 6, 7, 8),
    )


def test_a_small_table_is_one_table_chunk_in_markdown():
    [chunk] = chunk_blocks([table(2)])

    assert chunk.text == (
        "Revenue (in millions)\n\n"
        "| Segment | 2018 | 2019 |\n"
        "| --- | --- | --- |\n"
        "| Segment 0 | 0,100 | 0,200 |\n"
        "| Segment 1 | 1,100 | 1,200 |"
    )
    assert (chunk.page, chunk.bbox) == (4, (5, 6, 7, 8))
    assert chunk.table is not None
    assert chunk.table.rows[1] == ("Segment 1", "1,100", "1,200")


def test_a_table_is_never_merged_with_surrounding_text():
    chunks = chunk_blocks([text(5, page=4), table(1), text(5, page=4)])

    assert [chunk.table is not None for chunk in chunks] == [False, True, False]


def test_a_large_table_splits_with_caption_and_headings_repeated():
    chunks = chunk_blocks([table(200)])

    assert len(chunks) > 1
    for chunk in chunks:
        assert chunk.text.startswith("Revenue (in millions)\n\n| Segment | 2018 | 2019 |")
        assert estimate_tokens(chunk.text) <= 500
        assert (chunk.page, chunk.bbox) == (4, (5, 6, 7, 8))
    rows = [row for chunk in chunks if chunk.table for row in chunk.table.rows]
    assert rows == list(table(200).rows)


def test_a_pipe_inside_a_cell_does_not_break_the_markdown():
    block = TableBlock(header=("A|B",), rows=(("1\n2",),), page=1, bbox=(0, 0, 1, 1))

    [chunk] = chunk_blocks([block])

    assert chunk.text == "| A\\|B |\n| --- |\n| 1 2 |"


def test_a_table_without_a_caption_takes_the_text_that_introduces_it():
    heading = TextBlock("ENTERGY LOUISIANA, INC.", page=4, bbox=(0, 0, 1, 1))
    lead_in = TextBlock("Net revenue for 2003 compared to 2002:", page=4, bbox=(0, 1, 1, 2))

    chunks = chunk_blocks([heading, lead_in, table(1, caption="")])

    [stored] = [chunk for chunk in chunks if chunk.table]
    assert stored.table is not None
    assert stored.table.caption == (
        "ENTERGY LOUISIANA, INC. Net revenue for 2003 compared to 2002:"
    )
    assert stored.text.startswith(f"{stored.table.caption}\n\n| Segment |")


def test_a_long_introduction_keeps_the_page_heading_and_the_nearest_sentences():
    heading = TextBlock("ENTERGY TEXAS, INC.", page=4, bbox=(0, 0, 1, 1))
    filler = TextBlock("Costs rose in every region. " * 60, page=4, bbox=(0, 1, 1, 2))
    lead_in = TextBlock("The change in net revenue follows.", page=4, bbox=(0, 2, 1, 3))

    [*_, stored] = chunk_blocks([heading, filler, lead_in, table(1, caption="")])

    assert stored.table is not None
    assert stored.table.caption.startswith("ENTERGY TEXAS, INC. ")
    assert stored.table.caption.endswith("The change in net revenue follows.")
    assert len(stored.table.caption) <= 400


def test_text_from_an_earlier_page_does_not_introduce_a_table():
    [*_, stored] = chunk_blocks([text(5, page=3), table(1, caption="")])

    assert stored.table is not None
    assert stored.table.caption == ""
