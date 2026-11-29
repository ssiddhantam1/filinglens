# Features

## The agent

A Question is routed to your Filings, SEC financial data or the web, the Evidence is graded, and the Answer's Citations and figures are checked before it is presented. Each part can be switched off in `.env`; `AGENT=false` answers from your Filings alone. Web search sends search words to public search engines.

## Traces

The **Traces** screen shows every Question run on a time line, answered or not. Open a step to see what it was given and what it made: each search ranking with its scores, the SQL and its attempts, web results, the full prompts and replies, and each figure's check. Each field can be read laid out or as raw JSON, and copied. **View trace** under an Answer or an error opens it, and its trace ID is there to quote. It needs nothing extra.

Traces are kept in your database, each field cut to about 20 KB with Provider keys removed, and are removed after 30 days (`TRACE_RETENTION_DAYS`).

Each step is also logged to `traces/trace.jsonl` in the data folder, without Question or Answer text.

## Chunks

The **Chunks** screen lists the pieces each Filing was split into, with their page, type, estimated tokens and text. Search or filter them, and open a Chunk's page in the PDF. **View chunks** in the Filings panel opens one Filing's.

## Caching

Three caches live in Postgres, each with a setting in `.env` that turns it off.

- `EMBEDDING_CACHE`: the same text is embedded once.
- `ANSWER_CACHE`: for 24 hours after it was made (`ANSWER_CACHE_HOURS`), the same Question (ignoring case, spacing and a closing mark) from the same analyst reuses its Answer while the Filings, SEC data, models, settings and answering code are unchanged. Uploading a Filing clears it. Questions about the present, Answers that used the web and Answers made with a step passed over are never kept. A reused Answer shows a **cache hit** step in its trace.
- `EVAL_MODEL_CACHE`: Eval runs only. An identical prompt to the same model reuses the earlier reply; `--no-model-cache` asks afresh.

## Phoenix

Arize Phoenix is an optional local trace viewer, off by default. `make app-traced` runs the app sending to it, http://localhost:6006 shows the traces, and `make traces-stop` stops it.

### Phoenix login

Phoenix runs **without a login**. Its port is bound to 127.0.0.1, so other computers cannot reach it, but any program on this one can read the traces, which hold your Questions and Filing text. To turn the login on:

1. In `docker-compose.yml`, set `PHOENIX_ENABLE_AUTH: "true"` and add `PHOENIX_SECRET` with a long random value of your own (Phoenix refuses weak ones). Keep it out of git.
2. Run `make traces`, sign in at http://localhost:6006 as `admin@localhost` with the password `admin`, and change the password.
3. Create a system API key in Phoenix's settings and add `OTEL_EXPORTER_OTLP_HEADERS=authorization=Bearer%20<key>` to `.env`, which the app reads in Docker. For `make eval`, set the same variable in your shell.
