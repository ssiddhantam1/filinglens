# FilingLens

A research assistant over public-company filings, with every claim traced to its source. It states research facts and gives no investment advice.

https://github.com/user-attachments/assets/2d3d28b2-3755-42b1-ab44-d2afec42e7c9

## What it does

- **Answers with citations** that open the filing page, SEC data row or web page behind each claim.
- **Picks where to look:** your uploaded filings, SEC financial data or the web.
- **Checks the figures** in each answer against the evidence and flags any it cannot confirm.
- **Shows its work:** a trace of every step, and the chunks each filing was split into.

Built with FastAPI, LangGraph, PostgreSQL, Chroma and React, on free model tiers.

## Eval results

30 questions, five of each type, on 27 and 28 November 2026. **Hybrid** is hybrid retrieval and one answer. **Agent** adds routing, SEC data, web search and checks.

| Questions answered correctly | Hybrid  | Agent   |
| ---------------------------- | ------- | ------- |
| Filing lookups               | 5 / 5   | 4 / 5   |
| Calculations                 | 4 / 5   | 4 / 5   |
| Multi-step (two pages)       | 4 / 5   | 4 / 5   |
| SEC financial data           | 0 / 5   | 5 / 5   |
| Current facts (web)          | 0 / 5   | 5 / 5   |
| Unanswerable                 | 5 / 5   | 5 / 5   |
| **All 30**                   | **60%** | **90%** |

| Other scores                     | Hybrid | Agent |
| -------------------------------- | ------ | ----- |
| Expected source retrieved        | 56%    | 96%   |
| Claims supported by the evidence | 100%   | 100%  |
| Claims citing their support      | 97%    | 95%   |
| Median seconds per answer        | 1.6    | 6.2   |
| Mean tokens per answer           | 1,895  | 6,955 |

- **The agent's lead comes from SEC data and web questions**, which hybrid cannot reach. On the 15 filing questions, hybrid did slightly better (13 against 12).
- **A stricter count puts the agent at 87%:** it answered one unanswerable question with a greeting, and the judge accepted it.
- **Small sample:** one question moves a score by 3 points. The dense baseline was not run.
- **Setup:** `gpt-oss-120b` wrote answers, `gpt-oss-20b` routed and checked, and `qwen3.8-27b` judged. Correct also requires any expected number or name to appear in the answer.

[Full scorecard](backend/evals/reports/2026-11-28-508e295-438be40d797f.html) (download to view) · [How the evals work](backend/evals/README.md)

## Quick start

Needs Docker with the Compose and Buildx plugins ([Mac without Docker Desktop](docs/running.md#docker-on-a-mac)).

1. Make your settings file:

   ```bash
   cp .env.example .env
   ```

2. In `.env`, set `POSTGRES_PASSWORD` (`openssl rand -hex 24` makes one). To ask questions, also add a Cloudflare account id and token, and a Groq, OpenRouter or Gemini key.

3. Start the app:

   ```bash
   docker compose up --build
   ```

4. Open http://localhost:8080 and create an account. The first account gets [sample filings](sample/README.md).

The first build downloads a few GB.

## Commands

| Command           | What it does                                                    |
| ----------------- | --------------------------------------------------------------- |
| `make up`         | Start the app (and Colima, if that runs your Docker)            |
| `make down`       | Stop it, keeping your data                                      |
| `make db`         | Open a SQL prompt on the database                               |
| `make eval`       | Run the evals and write a scorecard                             |
| `make app-traced` | Run the app with the [Phoenix](docs/features.md#phoenix) viewer |
| `make demo-video` | Record the [demo video](demo/README.md)                         |

## More

- [Running it](docs/running.md): SEC data, setup without Docker, accounts, database access, tests
- [Features](docs/features.md): the agent, traces, chunks, caching, Phoenix
- [Glossary](CONTEXT.md) and [design decisions](docs/adr)
