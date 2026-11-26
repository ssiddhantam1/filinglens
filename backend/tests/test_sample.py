import base64
import json
import uuid

from fastapi.testclient import TestClient

from app.api.users import current_user
from app.core.config import REPO_ROOT, Settings
from app.db.models import DEFAULT_USER_ID, User
from app.main import create_app
from app.sample.bundle import export_bundle, load_bundle
from tests.fakes import FakeEmbedder, FakeParser, fake_providers, signed_in
from tests.test_questions_api import FILING

PDF = b"%PDF-1.7 sample filing"


def app_at(settings: Settings, embedder: FakeEmbedder | None = None):
    providers = fake_providers(embedder=embedder or FakeEmbedder())
    return create_app(settings, parser=FakeParser(FILING), providers=providers)


def make_bundle(settings: Settings, tmp_path):
    """A bundle exported from an installation that ingested one Filing."""
    source = settings.model_copy(update={"data_dir": tmp_path / "source"})
    app = app_at(source)
    other = User(id=uuid.uuid4())
    with app.state.sessions.begin() as session:
        session.add(other)
    client = TestClient(app)
    app.dependency_overrides[current_user] = lambda: other.id
    client.post("/filings", files={"file": ("acme.pdf", PDF, "application/pdf")})
    bundle = tmp_path / "bundle"
    export_bundle(app.state.sessions, app.state.index, other.id, ["acme.pdf"], bundle, "CC BY 4.0")
    return bundle


def load(app, bundle) -> int:
    return load_bundle(app.state.sessions, app.state.index, app.state.settings.data_dir, bundle)


def test_a_loaded_bundle_is_ready_to_ask_about_without_calling_a_provider(settings, tmp_path):
    bundle = make_bundle(settings, tmp_path)
    embedder = FakeEmbedder()
    app = app_at(settings.model_copy(update={"data_dir": tmp_path / "fresh"}), embedder)

    assert load(app, bundle) == 1

    assert embedder.embedded == []
    client = signed_in(app)
    [filing] = client.get("/filings").json()
    assert (filing["name"], filing["status"]) == ("acme.pdf", "done")
    assert client.get(f"/filings/{filing['id']}/file").content == PDF
    found = app.state.retrieval.retrieve("hardware net sales", DEFAULT_USER_ID, k=2)
    assert sorted(e.location.page for e in found.evidence) == [4, 9]
    assert found.strength.reranked
    [row] = [e for e in found.evidence if e.kind == "table_row"]
    assert [f.value for f in row.figures] == ["1,450"]


def test_loading_a_bundle_twice_changes_nothing(settings, tmp_path):
    bundle = make_bundle(settings, tmp_path)
    app = app_at(settings.model_copy(update={"data_dir": tmp_path / "fresh"}))
    load(app, bundle)
    client = signed_in(app)
    before = client.get("/filings").json()

    assert load(app, bundle) == 0

    assert client.get("/filings").json() == before


def test_the_first_account_sees_the_sample_filings(settings, tmp_path):
    bundle = make_bundle(settings, tmp_path)
    app = app_at(settings.model_copy(update={"data_dir": tmp_path / "fresh"}))
    load(app, bundle)
    client = TestClient(app)

    client.post("/auth/register", json={"email": "ana@example.com", "password": "long enough"})

    assert [f["name"] for f in client.get("/filings").json()] == ["acme.pdf"]


def test_the_shipped_sample_corpus_loads_with_its_attribution(settings, tmp_path):
    shipped = REPO_ROOT / "sample"
    manifest = json.loads((shipped / "manifest.json").read_text())
    app = app_at(settings)

    assert load(app, shipped) == len(manifest["filings"]) > 0

    assert "CC BY 4.0" in manifest["attribution"]
    chunks = [c for f in manifest["filings"] for c in f["chunks"]]
    assert {len(base64.b64decode(c["vector"])) for c in chunks} == {1024 * 4}
