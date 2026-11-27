"""Loading the corpus, with a fake parser."""

from sqlalchemy import update

from app.db.models import IngestionJob
from app.main import create_app
from evals.run import ingest
from tests.fakes import FakeParser, fake_providers, signed_in


def test_a_page_left_half_loaded_by_a_stopped_run_is_loaded_again(settings, tmp_path):
    app = create_app(settings, parser=FakeParser(), providers=fake_providers())
    page = tmp_path / "page_1.pdf"
    page.write_bytes(b"%PDF-1.7 one")
    pages = {"dev/pdf/ETR/2008/page_1.pdf": page}
    ingest(app, pages)
    ingest(app, pages)  # a second run skips what is loaded
    with app.state.sessions.begin() as session:
        session.execute(update(IngestionJob).values(status="running"))

    ingest(app, pages)

    assert signed_in(app).get("/filings").json()[0]["status"] == "done"
