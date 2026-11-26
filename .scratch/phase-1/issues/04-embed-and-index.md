# 04: Embed and index Chunks

**What to build:** Finished Ingestion jobs leave Chunks searchable by meaning, within the Cloudflare Budget.

**Blocked by:** 02

**Status:** ready-for-agent

- [ ] Embedding provider interface with a fake and a Cloudflare adapter
- [ ] Small resumable batches; retry and Budget handled inside the provider
- [ ] The vector index can be rebuilt from Postgres
