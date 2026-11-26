# 07: Hybrid Retrieval with reranking

**What to build:** Retrieval combines keyword and meaning matches and reranks them, unless config forces dense-only.

**Blocked by:** 05

**Status:** ready-for-agent

- [ ] BM25 over Postgres Chunks, fused with dense results
- [ ] Reranker shares the Cloudflare Budget
- [ ] Dense-only mode forced by config
- [ ] Callers are unchanged
