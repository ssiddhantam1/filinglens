"""Load the sample corpus: `uv run python -m app.sample`."""

from app.core.config import REPO_ROOT, Settings
from app.db.session import make_session_factory
from app.retrieval.index import VectorIndex
from app.sample.bundle import load_bundle

settings = Settings()
added = load_bundle(
    make_session_factory(settings),
    VectorIndex(settings.data_dir / "chroma"),
    settings.data_dir,
    REPO_ROOT / "sample",
)
print(f"Added {added} sample Filings.")
