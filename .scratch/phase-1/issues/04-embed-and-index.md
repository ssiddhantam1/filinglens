# 04: Embed and index Chunks

**What to build:** Finished Ingestion jobs leave Chunks searchable by meaning, within the Cloudflare Budget.

**Blocked by:** 02

**Status:** resolved

- [x] Embedding provider interface with a fake and a Cloudflare adapter
- [x] Small resumable batches; retry and Budget handled inside the provider
- [x] The vector index can be rebuilt from Postgres
