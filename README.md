# FilingLens

A research assistant over public-company filings, with every claim traced to its source.

## Setup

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

The first upload downloads Docling's layout models. Answering needs your own Groq or OpenRouter key and a Cloudflare account id and token in `.env`.

## Accounts

Create an account in the web app. The first account takes over everything uploaded before accounts existed; later ones start empty. Set `ALLOW_REGISTRATION=false` to stop new accounts. Sessions last `SESSION_DAYS` and are signed with `JWT_SECRET`, or with a secret made in the data folder when that is empty. Serving over https, set `SECURE_COOKIES=true`.

## The agent

A Question is routed to your Filings, SEC financial data or the web, the Evidence is graded, and the Answer's Citations and figures are checked before it is presented. Each part can be switched off in `.env`; `AGENT=false` answers from your Filings alone. Web search sends search words to public search engines.

For SEC financial data, download a quarter from the [Financial Statement Data Sets](https://www.sec.gov/data/financial-statement-data-sets) into `data/sec/`, then from `backend/`:

```bash
uv run python -m app.tablequery.load ../data/sec/2018q1.zip
```

Loading replaces what was loaded before, so name every quarter you want.

Tests use the `filinglens_test` database, which they wipe:

```bash
npm test
```
