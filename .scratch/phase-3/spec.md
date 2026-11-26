# Phase 3: accounts, history, polish and delivery

An analyst signs in, picks up earlier Conversations, works in a polished UI, and anyone can start the whole app with one command and a sample corpus.

- Email and password accounts. A signed JWT in an HttpOnly, SameSite=Strict cookie, so Filing page links work in a new tab. The first account takes over the default user's records (ADR 0005).
- Conversations group Questions and their Answers. Earlier ones do not yet influence later Answers.
- React + TypeScript with Tailwind and shadcn/ui. The live step list and page Citations stay.
- `docker compose up` starts Postgres, API and web app with a small pre-ingested sample corpus (Entergy pages from T2-RAGBench, CC BY 4.0), without calling any Provider.
- GitHub Actions runs formatting, type checks and tests with fake Providers only.
- A fuller Eval harness and tracing wait until Phase 2 is settled, because they touch the agent.

Out of scope: hosted demo, password reset, email verification, roles, conversation memory, rate limiting.

## Test seams

1. The HTTP API, with fake parser and Providers: accounts, isolation, Conversations.
2. The sample corpus loader: bundle in; Filings, Chunks and vectors out, seen through the API and Retrieval.
3. The web app: rendered screen and fake `fetch`.
4. Migrations: an existing Phase 2 database upgrades with its records intact.
