# The app, its database, evals and traces. `make up` starts Colima if that is what runs Docker.
PHOENIX := docker compose --profile tracing
LOCAL_PHOENIX := http://localhost:6006/v1/traces

.PHONY: up down db eval traces app-traced traces-stop demo-video

# Starts Colima if it is installed and stopped, then builds and starts the app.
up:
	@if command -v colima >/dev/null && ! colima status >/dev/null 2>&1; then colima start; fi
	docker compose up -d --build --wait

# Stops the app and Phoenix. Everything stored is kept.
down:
	$(PHOENIX) stop

# A SQL prompt on the app's database.
db:
	docker compose exec db psql -U filinglens -d filinglens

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

# Records, narrates and edits the demo video from the running app (`make up` first). Asks three
# Questions of the real Providers. Options: make demo-video ARGS="--draft"  (see demo/README.md)
demo-video:
	cd demo && uv run python -m pipeline $(ARGS)
