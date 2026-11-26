# FilingLens

A research assistant over public-company filings, with every claim traced to its source. Phase 1 is in progress.

## Setup

Needs Python 3.12, [uv](https://docs.astral.sh/uv/), Node and PostgreSQL 17.

```bash
createdb filinglens && createdb filinglens_test
```

```bash
cp .env.example .env
```

```bash
npm install
```

```bash
cd backend && uv sync && uv run alembic upgrade head
```

Run the API from `backend/`:

```bash
uv run uvicorn --factory app.main:create_app --reload
```

Tests use the `filinglens_test` database, which they wipe:

```bash
npm test
```
