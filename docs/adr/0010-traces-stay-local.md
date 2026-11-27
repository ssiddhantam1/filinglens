# Each Question's trace is saved locally, and nothing leaves the computer

Every step of a Question run is traced with OpenTelemetry: the graph's steps through OpenInference's LangChain instrumentation, and model calls, Retrieval's rankings, Web search, Table query and the Number check through our own spans. Each step records its input and output. One instrumentation feeds three places. Postgres keeps each run's steps under its analyst, for the Traces screen, whether or not it ended in an Answer. A small JSON-lines log in the data folder records steps without Question or Answer text. Arize Phoenix, run locally, receives them only when an endpoint is set.

Inputs and outputs hold Filing text, so each field is cut to about 20 KB, strings that look like keys are removed, and traces are deleted after a retention period (30 days unless set otherwise). Saving a trace never loses an Answer: it is a separate transaction whose failure is only logged.

Phoenix is an optional Docker Compose profile because it takes a few hundred MB of memory, so the app must work fully without it. We chose it over a hosted tracing service, which would send Questions and Filing text to another company.
