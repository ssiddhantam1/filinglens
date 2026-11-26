# 02: Router and grading

**What to build:** A small model picks the routes for a Question and judges whether the Evidence is enough, retrying once when it is weak.

**Blocked by:** 01

**Status:** ready-for-agent

- [ ] Routes: documents, table, web, direct; unreadable replies fall back to documents
- [ ] Weak Evidence retries Retrieval once with a better search, then Web search
- [ ] A failing small model never fails the Answer
