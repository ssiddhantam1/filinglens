# Running FilingLens

Commands run from the repository root unless said otherwise. Start with the [quick start](../README.md#quick-start).

## Docker on a Mac

Without Docker Desktop: `brew install colima docker docker-compose docker-buildx`, follow Homebrew's note about `cliPluginsExtraDirs`, then run `colima start`.

Set `WEB_PORT` to serve the app on another port than 8080. The first upload downloads Docling's layout models.

## SEC financial data

Download a quarter from the SEC's [Financial Statement Data Sets](https://www.sec.gov/data/financial-statement-data-sets) into `data/sec/`, then load it. With Docker:

```bash
docker compose run --rm -v ./data/sec:/downloads:ro api python -m app.tablequery.load /downloads/2018q1.zip
```

Without Docker, from `backend/`:

```bash
uv run python -m app.tablequery.load ../data/sec/2018q1.zip
```

Loading replaces what was loaded before, so name every quarter you want.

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

`uv run python -m app.sample` (from `backend/`) loads the sample corpus.

## Accounts

Create an account in the web app. The first account takes over everything uploaded before accounts existed; later ones start empty. Set `ALLOW_REGISTRATION=false` to stop new accounts. Sessions last `SESSION_DAYS` and are signed with `JWT_SECRET`, or with a secret made in the data folder when that is empty. Serving over https, set `SECURE_COOKIES=true`.

## Database access

`make up` starts the app (and Colima, if that runs your Docker); `make down` stops it and keeps everything stored. `make db` opens a SQL prompt on the app's database.

A database viewer such as DBeaver can connect with PostgreSQL to host `127.0.0.1`, port `5433` (or `DB_PORT`), database `filinglens`, user `filinglens`. The password is `POSTGRES_PASSWORD` in your `.env`. The port is open to this computer only; never publish it on another address.

To change the password of an existing database, change it inside Postgres first (`make db`, then `\password filinglens`), put the same value in `.env`, and run `make up`.

The SEC data is a DuckDB file. For a viewer, copy it out of the app and open the copy read-only with DBeaver's DuckDB driver:

```bash
docker compose cp api:/data/sec/facts.duckdb data/sec/app-facts.duckdb
```

## Tests

Tests use the `filinglens_test` database (or `TEST_DATABASE_URL`), which they wipe:

```bash
npm test
```
