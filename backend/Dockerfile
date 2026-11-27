# two stages: the first has uv and builds the virtualenv, the second copies only that
# venv and the app code, so the final image carries no package manager or build cache.

FROM python:3.12-slim AS builder
COPY --from=ghcr.io/astral-sh/uv:0.7.20 /uv /bin/uv
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy
WORKDIR /app

# dependencies first, in their own layer: this only rebuilds when pyproject/uv.lock change,
# not on every code edit. --frozen = install exactly what uv.lock says, never re-resolve.
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project


FROM python:3.12-slim
RUN useradd --system --uid 1001 --no-create-home app
WORKDIR /app
COPY --from=builder /app/.venv ./.venv
COPY app ./app

ENV PATH="/app/.venv/bin:$PATH" PYTHONUNBUFFERED=1
USER app
EXPOSE 8000

# slim images have no curl, so the check uses python itself
HEALTHCHECK --interval=15s --timeout=3s --start-period=10s --retries=3 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=2)"

# exec form so uvicorn is pid 1 and receives SIGTERM directly (that's what triggers the lifespan shutdown)
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
