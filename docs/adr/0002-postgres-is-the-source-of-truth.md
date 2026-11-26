# Postgres is the source of truth and the vector index is rebuildable

Chunk text, page and bounding box live in Postgres. ChromaDB holds only vectors keyed by chunk id and can be rebuilt from Postgres, and a vector hit with no matching Postgres chunk is ignored. The keyword (BM25) index is likewise built from Postgres chunks. This avoids keeping two stores transactionally consistent.
