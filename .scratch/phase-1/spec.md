# Phase 1: RAG baseline

An analyst uploads a Filing, watches its Ingestion job finish, asks a Question and sees a streamed Answer with page Citations.

- Hybrid Retrieval (meaning plus keyword) with reranking, and a dense-only mode forced by config for the Baseline comparison.
- Tables are their own Chunks; every Chunk keeps its page and bounding box.
- Context sent to a model stays near 4K tokens per call.
- The UI receives typed SSE events (`retrieving`, `generating`, `done`) and shows a collapsible step list.
- Provider modules respect Budgets.
- The first 10 Eval questions, from T2-RAGBench for one company, live in `backend/evals/`.

Out of scope: agent graph, Web search, Table query, Number check (Phase 2); auth, history, CI, Docker Compose (Phase 3).

Stack: FastAPI, Postgres, ChromaDB, LangChain/LangGraph where it earns its place, React + TypeScript. See `docs/adr/`.

## Test seams

Tests observe behaviour only here:

1. The HTTP API, with fake parser and Providers.
2. The parser: PDF in, text and table blocks with page and bounding box out.
3. Chunking: blocks in, Chunks out.
4. The Provider interfaces, with adapters tested against a fake HTTP transport.
5. Retrieval: Question, user and k in, Evidence and Strength signal out.
