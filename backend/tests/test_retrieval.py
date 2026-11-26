import uuid

import pytest
from fastapi.testclient import TestClient

from app.db.models import DEFAULT_USER_ID, User
from app.db.session import make_session_factory
from app.ingestion.blocks import TableBlock, TextBlock
from app.main import create_app
from app.providers.base import ProviderError
from app.retrieval.rebuild import rebuild_index
from tests.fakes import PDF_BYTES, FakeEmbedder, FakeParser, FakeReranker, fake_providers


def paragraph(text: str, page: int) -> TextBlock:
    return TextBlock(text, page=page, bbox=(1, 2, 3, 4))


FILING = [
    paragraph("Hardware demand was strong in every region.", 1),
    paragraph("The board declared a quarterly dividend.", 2),
    paragraph("Litigation risk increased after the ruling.", 3),
]


def ingest(settings, blocks=FILING, content=PDF_BYTES, **providers):
    app = create_app(settings, parser=FakeParser(blocks), providers=fake_providers(**providers))
    client = TestClient(app)
    response = client.post("/filings", files={"file": ("acme.pdf", content, "application/pdf")})
    return app, client, response.json()


@pytest.mark.parametrize("mode", ["dense", "hybrid"])
def test_returns_the_best_matching_evidence_with_its_source_location(settings, mode):
    app, _, upload = ingest(settings.model_copy(update={"retrieval_mode": mode}))

    found = app.state.retrieval.retrieve("Was a dividend declared?", DEFAULT_USER_ID, k=1)

    [evidence] = found.evidence
    assert evidence.kind == "passage"
    assert evidence.text == "The board declared a quarterly dividend."
    assert str(evidence.location.filing_id) == upload["filing_id"]
    assert evidence.location.filing_name == "acme.pdf"
    assert (evidence.location.page, evidence.location.bbox) == (2, (1, 2, 3, 4))


def test_each_table_row_is_evidence_with_exact_values_and_unit(settings):
    table = TableBlock(
        header=("Segment", "2018", "2019", "Change"),
        rows=(("Hardware", "$1,200", "$1,450", "21%"), ("Services", "800", "(975)", "")),
        caption="Net sales (in millions)",
        page=7,
        bbox=(1, 2, 3, 4),
    )
    app, _, _ = ingest(settings, [table])

    found = app.state.retrieval.retrieve("hardware net sales", DEFAULT_USER_ID, k=5)

    hardware, services = found.evidence
    assert hardware.kind == "table_row"
    assert hardware.location.row == "Hardware"
    assert hardware.location.page == 7
    assert [(f.column, f.value, f.unit) for f in hardware.figures] == [
        ("2018", "$1,200", "millions"),
        ("2019", "$1,450", "millions"),
        ("Change", "21%", "%"),
    ]
    assert [(f.column, f.value) for f in services.figures] == [("2018", "800"), ("2019", "(975)")]
    assert "Net sales (in millions)" in hardware.text
    assert "2019: $1,450" in hardware.text


@pytest.mark.parametrize("mode", ["dense", "hybrid"])
def test_never_returns_another_users_evidence(settings, mode):
    app, _, _ = ingest(settings.model_copy(update={"retrieval_mode": mode}))
    with make_session_factory(settings).begin() as session:
        other = User(id=uuid.uuid4())
        session.add(other)

    found = app.state.retrieval.retrieve("dividend", other.id, k=5)

    assert found.evidence == []
    assert (found.strength.top_score, found.strength.above_threshold) == (0.0, 0)


def test_ignores_vector_hits_that_have_no_chunk_in_postgres(settings):
    app, _, _ = ingest(settings.model_copy(update={"retrieval_mode": "dense"}))
    [orphan] = FakeEmbedder().embed(["dividend dividend"])
    app.state.index.add([uuid.uuid4()], [orphan], DEFAULT_USER_ID)

    found = app.state.retrieval.retrieve("dividend", DEFAULT_USER_ID, k=2)

    assert len(found.evidence) == 2


def test_strength_signal_reports_top_score_and_count_above_threshold(settings):
    app, _, _ = ingest(settings.model_copy(update={"min_rerank_score": 0.5}))

    found = app.state.retrieval.retrieve("quarterly dividend", DEFAULT_USER_ID, k=3)

    assert found.strength.top_score == 1.0
    assert found.strength.above_threshold == 1
    assert found.strength.reranked


def test_hybrid_finds_a_keyword_match_that_meaning_search_misses(settings):
    class BlindEmbedder(FakeEmbedder):
        """Puts every text in the same place, so only keywords can tell them apart."""

        def embed(self, texts):
            return [[1.0, 0.0] for _ in texts]

    blocks = [paragraph(f"Filler paragraph number {n}.", n) for n in range(1, 40)]
    blocks.append(paragraph("The Zanzibar facility closed.", 40))
    app, _, _ = ingest(settings, blocks, embedder=BlindEmbedder())

    found = app.state.retrieval.retrieve("Zanzibar", DEFAULT_USER_ID, k=1)

    assert found.evidence[0].location.page == 40


def test_dense_only_mode_never_reranks(settings):
    reranker = FakeReranker()
    app, _, _ = ingest(settings.model_copy(update={"retrieval_mode": "dense"}), reranker=reranker)

    found = app.state.retrieval.retrieve("dividend", DEFAULT_USER_ID, k=2)

    assert reranker.calls == 0
    assert not found.strength.reranked


def test_still_answers_when_the_reranker_is_unavailable(settings):
    app, _, _ = ingest(settings, reranker=FakeReranker(error=ProviderError("down")))

    found = app.state.retrieval.retrieve("quarterly dividend", DEFAULT_USER_ID, k=1)

    assert found.evidence[0].location.page == 2
    assert not found.strength.reranked


def test_embedding_that_runs_out_of_budget_resumes_where_it_stopped(settings):
    blocks = [paragraph(f"Paragraph {n}. " + "words " * 300, n) for n in range(1, 41)]
    embedder = FakeEmbedder(fail_after=16)
    app, client, first = ingest(settings, blocks, embedder=embedder)
    job = client.get(f"/jobs/{first['job_id']}").json()
    assert job["status"] == "failed"
    assert "budget" in job["error"]

    embedder.fail_after = None
    app.state.parser.error = "must not parse again"
    second = client.post("/filings", files={"file": ("a.pdf", PDF_BYTES, "application/pdf")})

    assert client.get(f"/jobs/{second.json()['job_id']}").json()["status"] == "done"
    assert len(embedder.embedded) == len(set(embedder.embedded)) == 40


def test_the_vector_index_can_be_rebuilt_from_postgres(settings, tmp_path):
    ingest(settings)
    fresh = settings.model_copy(update={"data_dir": tmp_path / "empty", "retrieval_mode": "dense"})
    app = create_app(fresh, parser=FakeParser(), providers=fake_providers())
    dense = app.state.retrieval
    assert dense.retrieve("dividend", DEFAULT_USER_ID, k=1).evidence == []

    rebuild_index(app.state.sessions, app.state.providers.embedder, app.state.index)

    assert dense.retrieve("dividend", DEFAULT_USER_ID, k=1).evidence


def test_a_table_whose_first_column_is_data_keeps_every_figure(settings):
    table = TableBlock(
        header=("2008 (In Thousands)", "2007 (In Thousands)"),
        rows=(("$61,236", "($2,791)"),),
        page=1,
        bbox=(1, 2, 3, 4),
    )
    app, _, _ = ingest(settings, [table])

    [row] = app.state.retrieval.retrieve("money pool", DEFAULT_USER_ID, k=1).evidence

    assert row.location.row is None
    assert [(f.value, f.unit) for f in row.figures] == [
        ("$61,236", "thousands"),
        ("($2,791)", "thousands"),
    ]


def test_units_are_not_given_to_years_or_per_share_figures(settings):
    table = TableBlock(
        header=("Year", "Net sales", "Earnings per share", "Shares"),
        rows=(("2019", "1,450", "$2.10", "300"),),
        caption="(in thousand)",
        page=1,
        bbox=(1, 2, 3, 4),
    )
    app, _, _ = ingest(settings, [table])

    [row] = app.state.retrieval.retrieve("net sales", DEFAULT_USER_ID, k=1).evidence

    assert row.location.row == "2019"
    assert [(f.column, f.unit) for f in row.figures] == [
        ("Net sales", "thousands"),
        ("Earnings per share", ""),
        ("Shares", ""),
    ]


def test_chunks_that_were_never_indexed_are_not_retrieved(settings):
    blocks = [paragraph(f"Dividend {n}. " + "words " * 300, n) for n in range(1, 21)]
    app, _, _ = ingest(settings, blocks, embedder=FakeEmbedder(fail_after=16))
    app.state.providers.embedder.fail_after = None

    found = app.state.retrieval.retrieve("dividend", DEFAULT_USER_ID, k=20)

    assert len(found.evidence) == 16


def test_a_stopped_rebuild_can_resume(settings):
    blocks = [paragraph(f"Paragraph {n}. " + "words " * 300, n) for n in range(1, 41)]
    app, _, _ = ingest(settings, blocks)
    embedder = FakeEmbedder(fail_after=16)
    state = app.state
    with pytest.raises(ProviderError):
        rebuild_index(state.sessions, embedder, state.index)
    embedder.fail_after = None

    rebuild_index(state.sessions, embedder, state.index, resume=True)

    assert len(embedder.embedded) == 40


@pytest.mark.parametrize(
    ("header", "caption", "unit"),
    [
        ("(In Thousands)", "Sales rose $39 million, shown in millions elsewhere.", "thousands"),
        ("2019", "Net sales rose by $39 million as follows.", ""),
    ],
)
def test_a_figure_mentioned_in_the_introduction_does_not_set_the_unit(
    settings, header, caption, unit
):
    table = TableBlock(
        header=("Item", header),
        rows=(("Net sales", "1,450"),),
        caption=caption,
        page=1,
        bbox=(1, 2, 3, 4),
    )
    app, _, _ = ingest(settings, [table])

    [row] = app.state.retrieval.retrieve("net sales", DEFAULT_USER_ID, k=1).evidence

    assert row.figures[0].unit == unit
