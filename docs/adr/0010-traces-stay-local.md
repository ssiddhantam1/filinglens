# Each Answer's trace is saved with it, and nothing leaves the computer

Every step of an Answer is traced with OpenTelemetry: the graph's steps through the LangChain instrumentation, and model calls, Retrieval, Web search and Table query through our own spans. One instrumentation feeds three places. Postgres keeps each saved Answer's steps under its analyst, for the Traces screen. A small JSON-lines log in the data folder records steps without Question or Answer text. Arize Phoenix, run locally, receives the full inputs and outputs only when an endpoint is set.

Phoenix is an optional Docker Compose profile because it takes a few hundred MB of memory, so the app must work fully without it. We chose it over a hosted tracing service, which would send Questions and Filing text to another company. A failed Answer is not saved, so it has no trace on the Traces screen; the log records its steps.
