# 05: Retrieval returns Evidence

**What to build:** Given a Question, a user and k, Retrieval returns Evidence and a Strength signal.

**Blocked by:** 04

**Status:** ready-for-agent

- [ ] Never returns another user's Evidence
- [ ] Ignores vector hits with no Postgres Chunk
- [ ] Evidence carries Source location and, for table rows, exact value and unit
- [ ] Strength signal gives top score and count above threshold
