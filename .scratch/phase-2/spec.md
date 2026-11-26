# Phase 2: agent, Web search, Table query, Number check

An analyst asks a Question and an agent picks where to look (Filings, SEC financial data, the web), judges whether the Evidence is enough, writes an Answer, and checks its Citations and figures before presenting it.

- A LangGraph agent with a router; a Question can use more than one route.
- Weak Evidence retries Retrieval once, then turns to Web search. Retries are capped.
- Web search uses ddgs result snippets. Web Evidence is citable and never verified.
- Table query writes SQL over SEC Financial Statement Data Sets in DuckDB. It owns SQL safety: a parser check, one table's schema, one retry.
- The Number check normalises units and parentheses, with a tolerance of half the last shown digit. A mismatch retries the Answer once, then shows an "unverified figure" flag.
- Step events are emitted from one place over typed SSE.
- Context sent to a model stays near 4K tokens per call; Groq free limits are tight.
- Every agent feature must beat the plain hybrid Baseline on evals, so the plain path stays available by config.

Out of scope: fetching web page text, spreadsheet uploads, conversation memory, auth, history, CI, Docker Compose.

## Test seams

1. The HTTP API, running the whole agent graph with fake Providers.
2. The Number check: Answer text and Evidence in, checked figures out.
3. Table query: Question in, Evidence out, over a small DuckDB built by the loader.
4. The SEC data loader: ZIP in, DuckDB file out.
5. The Provider interfaces, with adapters tested against a fake transport.
