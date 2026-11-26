"""Sample corpus bundles: ingested Filings that load without calling any Provider.

A bundle is a folder holding `manifest.json` (each Filing's Chunks and vectors) and the PDFs.
"""

import base64
import hashlib
import json
import uuid
from collections.abc import Sequence
from pathlib import Path

import numpy as np
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.db.models import DEFAULT_USER_ID, ChunkRecord, Filing, IngestionJob
from app.retrieval.index import VectorIndex

CHUNK_FIELDS = ("position", "kind", "text", "page", "bbox", "table_data")


def export_bundle(
    sessions: sessionmaker[Session],
    index: VectorIndex,
    user_id: uuid.UUID,
    names: Sequence[str],
    folder: Path,
    attribution: str,
) -> None:
    """Writes the named Filings of one analyst, which must be fully indexed."""
    folder.mkdir(parents=True, exist_ok=True)
    filings = []
    with sessions() as session:
        for name in names:
            filing = session.scalars(
                select(Filing).where(Filing.user_id == user_id, Filing.name == name)
            ).one()
            chunks = session.scalars(
                select(ChunkRecord)
                .where(ChunkRecord.filing_id == filing.id)
                .order_by(ChunkRecord.position)
            ).all()
            vectors = index.vectors([chunk.id for chunk in chunks])
            (folder / name).write_bytes(Path(filing.path).read_bytes())
            filings.append(
                {
                    "name": name,
                    "chunks": [
                        {field: getattr(chunk, field) for field in CHUNK_FIELDS}
                        | {"vector": _packed(vectors[chunk.id])}
                        for chunk in chunks
                    ],
                }
            )
    manifest = {"attribution": attribution, "filings": filings}
    (folder / "manifest.json").write_text(json.dumps(manifest, indent=1) + "\n")


def load_bundle(
    sessions: sessionmaker[Session],
    index: VectorIndex,
    data_dir: Path,
    folder: Path,
) -> int:
    """Gives the default user each Filing it does not hold yet, and says how many.

    The first account takes over the default user, and with it the sample Filings.
    """
    manifest = json.loads((folder / "manifest.json").read_text())
    added = 0
    for entry in manifest["filings"]:
        content = (folder / entry["name"]).read_bytes()
        digest = hashlib.sha256(content).hexdigest()
        path = data_dir / "filings" / str(DEFAULT_USER_ID) / f"{digest}.pdf"
        with sessions.begin() as session:
            held = session.scalar(
                select(Filing.id).where(Filing.user_id == DEFAULT_USER_ID, Filing.sha256 == digest)
            )
            if held:
                continue
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(content)
            filing = Filing(
                user_id=DEFAULT_USER_ID, name=entry["name"], sha256=digest, path=str(path)
            )
            session.add(IngestionJob(user_id=DEFAULT_USER_ID, filing=filing, status="done"))
            chunks = [
                ChunkRecord(
                    id=uuid.uuid4(),
                    user_id=DEFAULT_USER_ID,
                    filing=filing,
                    indexed=True,
                    **{field: chunk[field] for field in CHUNK_FIELDS},
                )
                for chunk in entry["chunks"]
            ]
            session.add_all(chunks)
            # Before the commit: a vector with no Chunk is ignored (ADR 0002).
            index.add(
                [chunk.id for chunk in chunks],
                [_unpacked(chunk["vector"]) for chunk in entry["chunks"]],
                DEFAULT_USER_ID,
            )
        added += 1
    return added


# Vectors are stored as base64 of 32-bit floats, a quarter of the size of JSON numbers.
def _packed(vector: Sequence[float]) -> str:
    return base64.b64encode(np.asarray(vector, dtype="<f4").tobytes()).decode()


def _unpacked(text: str) -> list[float]:
    return np.frombuffer(base64.b64decode(text), dtype="<f4").tolist()
