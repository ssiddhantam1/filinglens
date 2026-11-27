# Evals and traces. Needs Docker running (on a Mac without Docker Desktop: colima start).
PHOENIX := docker compose --profile tracing
LOCAL_PHOENIX := http://localhost:6006/v1/traces

.PHONY: eval traces app-traced traces-stop

# Scores dense, hybrid and agent on the Eval questions. Calls real Providers; stops at a free
# limit and carries on when run again. Options: make eval ARGS="--only sec_4 web_2"
eval: traces
	cd backend && TRACING_ENDPOINT=$(LOCAL_PHOENIX) uv run python -m evals.run $(ARGS)

# Phoenix alone, to browse traces at http://localhost:6006
traces:
	$(PHOENIX) up -d --wait phoenix

# The whole app, sending its traces to Phoenix. Plain `docker compose up -d` turns that off.
app-traced:
	TRACING_ENDPOINT=http://phoenix:6006/v1/traces $(PHOENIX) up -d --build --wait

# Frees Phoenix's memory. Its traces are kept.
traces-stop:
	$(PHOENIX) stop phoenix
