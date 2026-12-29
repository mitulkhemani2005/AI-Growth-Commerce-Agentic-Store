FROM ghcr.io/astral-sh/uv:0.14.0 AS uv
FROM python:3.13-slim-bookworm AS dependencies

WORKDIR /app
COPY --from=uv /uv /usr/local/bin/uv
COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-dev --no-python-downloads --no-cache

FROM python:3.13-slim-bookworm

ENV PATH="/app/.venv/bin:$PATH" \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1
WORKDIR /app
RUN groupadd --gid 10001 nova \
    && useradd --uid 10001 --gid nova --no-create-home nova \
    && install -d -o nova -g nova /app/.runtime
COPY --from=dependencies /app/.venv /app/.venv
COPY backend/ backend/
COPY agents_office/app/ agents_office/app/
COPY data/inventory.json data/inventory.json
COPY static/images/ static/images/

USER nova
EXPOSE 8000
CMD ["uvicorn", "backend.main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "1"]
