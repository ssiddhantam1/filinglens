"""The sample corpus. From `backend/`:

`uv run python -m app.sample` loads it.
`uv run python -m app.sample export NAME...` rewrites it from the default user's Filings of those
names, in the database and data folder that Settings name.
"""

import sys

from app.core.config import REPO_ROOT, Settings
from app.db.models import DEFAULT_USER_ID
from app.db.session import make_session_factory
from app.retrieval.index import VectorIndex
from app.sample.bundle import export_bundle, load_bundle

ATTRIBUTION = (
    "Pages of Entergy Corporation annual reports, from the FinQA part of T2-RAGBench "
    "(https://huggingface.co/datasets/G4KMU/t2-ragbench, arXiv 2506.12071), licensed CC BY 4.0. "
    "Text and tables were extracted with Docling and embedded with bge-m3."
)


def main(arguments: list[str]) -> None:
    export = arguments[:1] == ["export"]
    if arguments and not (export and arguments[1:]):
        sys.exit(__doc__)
    settings = Settings()
    sessions = make_session_factory(settings)
    index = VectorIndex(settings.data_dir / "chroma")
    folder = REPO_ROOT / "sample"
    if export:
        export_bundle(sessions, index, DEFAULT_USER_ID, arguments[1:], folder, ATTRIBUTION)
        print(f"Wrote {len(arguments[1:])} Filings to {folder}.")
    else:
        print(f"Added {load_bundle(sessions, index, settings.data_dir, folder)} sample Filings.")


if __name__ == "__main__":
    main(sys.argv[1:])
