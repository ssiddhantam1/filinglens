# 07: Hybrid Retrieval with reranking

**What to build:** Retrieval combines keyword and meaning matches and reranks them, unless config forces dense-only.

**Blocked by:** 05

**Status:** resolved

- [x] BM25 over Postgres Chunks, fused with dense results
- [x] Reranker shares the Cloudflare Budget
- [x] Dense-only mode forced by config
- [x] Callers are unchanged
