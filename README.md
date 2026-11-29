# FilingLens

A research assistant over public-company filings, with every claim traced to its source.

https://github.com/user-attachments/assets/2d3d28b2-3755-42b1-ab44-d2afec42e7c9

## Eval results

30 questions, five of each type, asked on 27 and 28 November 2026. **Hybrid** is hybrid retrieval followed by one answer; **Agent** adds routing, SEC data, web search and checks. Both used the same Groq models: `gpt-oss-120b` for answers and `gpt-oss-20b` for routing, grading and checks. A different model, `qwen3.8-27b`, judged them.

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

How to read these:

- **The agent's lead comes from SEC data and web questions**, which the hybrid path cannot reach. On the 15 questions answered from filings, hybrid did slightly better: 13 against 12.
- **A stricter count puts the agent at 87%.** Asked for a company's income in 2031, it replied with a greeting, and the judge accepted that as "does not know".
- It is a small set, so one question moves a score by 3 points. The dense baseline was not run, to save the free model limit.
- Correct means the judge agrees and, where a number or name is expected, the answer states it. Current facts are as of 27 November 2026.

The [scorecard](backend/evals/reports/2026-11-28-508e295-438be40d797f.html) (download it to view) lists every question and answer. [How the evals work](backend/evals/README.md).

## Quick start with Docker

Needs Docker with the Compose and Buildx plugins. On a Mac without Docker Desktop: `brew install colima docker docker-compose docker-buildx`, follow Homebrew's note about `cliPluginsExtraDirs`, then run `colima start`.

Copy the settings file, then set `POSTGRES_PASSWORD` in `.env` to a long random value (`openssl rand -hex 24` makes one):

```bash
cp .env.example .env
```

```bash
docker compose up --build
```

Open http://localhost:8080 (set `WEB_PORT` for another port) and create an account. The first account holds a small sample corpus: pages of Entergy's annual reports ([source and licence](sample/README.md)). To ask Questions, add your Provider keys to `.env` and start again. The first build downloads a few GB, and the first upload downloads Docling's layout models.

For SEC financial data (see [The agent](#the-agent)), put a quarter's ZIP in `data/sec/` and run:

```bash
docker compose run --rm -v ./data/sec:/downloads:ro api python -m app.tablequery.load /downloads/2018q1.zip
```

## Looking at the data

`make up` starts the app (and Colima, if that runs your Docker); `make down` stops it and keeps everything stored. `make db` opens a SQL prompt on the app's database.

A database viewer such as DBeaver can connect with PostgreSQL to host `127.0.0.1`, port `5433` (or `DB_PORT`), database `filinglens`, user `filinglens`. The password is `POSTGRES_PASSWORD` in your `.env`. The port is open to this computer only; never publish it on another address.

To change the password of an existing database, change it inside Postgres first (`make db`, then `\password filinglens`), put the same value in `.env`, and run `make up`.

The SEC data is a DuckDB file. For a viewer, copy it out of the app and open the copy read-only with DBeaver's DuckDB driver:

```bash
docker compose cp api:/data/sec/facts.duckdb data/sec/app-facts.duckdb
```

## Caching

Three caches live in Postgres, each with a setting in `.env` that turns it off.

- `EMBEDDING_CACHE`: the same text is embedded once.
- `ANSWER_CACHE`: for 24 hours after it was made (`ANSWER_CACHE_HOURS`), the same Question (ignoring case, spacing and a closing mark) from the same analyst reuses its Answer while the Filings, SEC data, models, settings and answering code are unchanged. Uploading a Filing clears it. Questions about the present, Answers that used the web and Answers made with a step passed over are never kept. A reused Answer shows a **cache hit** step in its trace.
- `EVAL_MODEL_CACHE`: Eval runs only. An identical prompt to the same model reuses the earlier reply; `--no-model-cache` asks afresh.

## Chunks

The **Chunks** screen lists the pieces each Filing was split into, with their page, type, estimated tokens and text. Search or filter them, and open a Chunk's page in the PDF. **View chunks** in the Filings panel opens one Filing's.

## Evals and traces

The **Traces** screen shows every Question run on a time line, answered or not. Open a step to see what it was given and what it made: each search ranking with its scores, the SQL and its attempts, web results, the full prompts and replies, and each figure's check. Each field can be read laid out or as raw JSON, and copied. **View trace** under an Answer or an error opens it, and its trace ID is there to quote. It needs nothing extra.

Traces are kept in your database, each field cut to about 20 KB with Provider keys removed, and are removed after 30 days (`TRACE_RETENTION_DAYS`).

`make eval` scores the dense baseline, hybrid retrieval and the agent on 30 questions, and writes an HTML scorecard ([how it works](backend/evals/README.md)). Each step of each Answer is logged to `traces/trace.jsonl` in the data folder, without Question or Answer text. For a visual view, Arize Phoenix runs locally as an optional service that is off by default: `make app-traced` runs the app sending to it, http://localhost:6006 shows the traces, and `make traces-stop` stops it.

### Phoenix login

Phoenix runs **without a login**. Its port is bound to 127.0.0.1, so other computers cannot reach it, but any program on this one can read the traces, which hold your Questions and Filing text. To turn the login on:

1. In `docker-compose.yml`, set `PHOENIX_ENABLE_AUTH: "true"` and add `PHOENIX_SECRET` with a long random value of your own (Phoenix refuses weak ones). Keep it out of git.
2. Run `make traces`, sign in at http://localhost:6006 as `admin@localhost` with the password `admin`, and change the password.
3. Create a system API key in Phoenix's settings and add `OTEL_EXPORTER_OTLP_HEADERS=authorization=Bearer%20<key>` to `.env`, which the app reads in Docker. For `make eval`, set the same variable in your shell.

## Demo video

With the app running, `make demo-video` records it, narrates it and edits the video and a GIF
([how it works](demo/README.md)).

## Setup without Docker

Needs Python 3.12, [uv](https://docs.astral.sh/uv/), Node and PostgreSQL 17.

```bash
createdb filinglens && createdb filinglens_test
```

```bash
cp .env.example .env
```

```bash
npm install && npm install --prefix frontend
```

```bash
cd backend && uv sync && uv run alembic upgrade head
```

Run the API from `backend/`:

```bash
uv run uvicorn --factory app.main:create_app --reload
```

Run the web app from `frontend/`, then open the address it prints:

```bash
npm run dev
```

The first upload downloads Docling's layout models. Answering needs your own Groq, Gemini or OpenRouter key and a Cloudflare account id and token in `.env`. With more than one chat key, they are tried in the order Groq, OpenRouter, Gemini; Google may use Gemini free-tier content to improve its products.

## Accounts

Create an account in the web app. The first account takes over everything uploaded before accounts existed; later ones start empty. Set `ALLOW_REGISTRATION=false` to stop new accounts. Sessions last `SESSION_DAYS` and are signed with `JWT_SECRET`, or with a secret made in the data folder when that is empty. Serving over https, set `SECURE_COOKIES=true`.

## The agent

A Question is routed to your Filings, SEC financial data or the web, the Evidence is graded, and the Answer's Citations and figures are checked before it is presented. Each part can be switched off in `.env`; `AGENT=false` answers from your Filings alone. Web search sends search words to public search engines.

For SEC financial data, download a quarter from the [Financial Statement Data Sets](https://www.sec.gov/data/financial-statement-data-sets) into `data/sec/`, then from `backend/`:

```bash
uv run python -m app.tablequery.load ../data/sec/2018q1.zip
```

Loading replaces what was loaded before, so name every quarter you want.

`uv run python -m app.sample` (from `backend/`) loads the sample corpus here too.

Tests use the `filinglens_test` database (or `TEST_DATABASE_URL`), which they wipe:

```bash
npm test
```
