# syntax=docker/dockerfile:1
# API image with the embedding model and vector index baked in: the container starts
# ready, needs no volume, and makes no network calls except to the Claude API.

FROM python:3.12-slim

COPY --from=ghcr.io/astral-sh/uv:0.13.13 /uv /usr/local/bin/uv

ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never \
    PYTHONUNBUFFERED=1 \
    HF_HOME=/app/.cache/huggingface \
    HF_HUB_DISABLE_TELEMETRY=1 \
    PATH="/app/.venv/bin:$PATH"

WORKDIR /app

# Dependencies first: this layer is reused until uv.lock changes.
COPY pyproject.toml uv.lock ./
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --locked --no-dev --no-install-project

COPY README.md ./
COPY src ./src
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --locked --no-dev

# Download the model and build the index at build time (corpus is pinned, so this is
# reproducible), then forbid Hub calls at runtime.
COPY corpus ./corpus
COPY scripts/ingest.py ./scripts/ingest.py
RUN python scripts/ingest.py
ENV HF_HUB_OFFLINE=1

RUN useradd --create-home --uid 1000 app && chown -R app:app /app/data  # Chroma writes lock/WAL files
USER app

EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=60s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:8000/health')"

CMD ["uvicorn", "ask_the_docs.api.main:create_app", "--factory", "--host", "0.0.0.0", "--port", "8000"]
