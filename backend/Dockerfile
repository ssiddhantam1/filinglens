# Built from the repository root: see docker-compose.yml.
FROM python:3.12-slim

# Libraries Docling's PDF and image handling needs.
RUN apt-get update \
 && apt-get install -y --no-install-recommends libgl1 libglib2.0-0 \
 && rm -rf /var/lib/apt/lists/*
COPY --from=ghcr.io/astral-sh/uv:0.13 /uv /usr/local/bin/uv

WORKDIR /srv/backend
ENV UV_LINK_MODE=copy UV_COMPILE_BYTECODE=1 UV_PYTHON_DOWNLOADS=never
COPY backend/pyproject.toml backend/uv.lock ./
RUN uv sync --frozen --no-dev --no-cache

COPY backend/ ./
COPY sample/ ../sample/

RUN useradd --create-home app && mkdir /data && chown app /data
USER app
ENV PATH=/srv/backend/.venv/bin:$PATH
EXPOSE 8000
# One server process: interrupted Ingestion jobs are failed at startup (ADR 0003).
CMD ["sh", "-c", "alembic upgrade head && python -m app.sample && exec uvicorn --factory app.main:create_app --host 0.0.0.0 --port 8000"]
