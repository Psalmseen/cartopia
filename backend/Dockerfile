FROM python:3.13-slim AS base

COPY --from=ghcr.io/astral-sh/uv:0.10.11 /uv /uvx /bin/

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PROJECT_ENVIRONMENT=/opt/venv \
    PATH="/opt/venv/bin:$PATH"

WORKDIR /app

# Install dependencies first (cached layer)
COPY pyproject.toml uv.lock ./

# ---- dev: used by docker-compose (source is bind-mounted) ----
FROM base AS dev
RUN uv sync --frozen --no-install-project
COPY . .
EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]

# ---- build: runtime dependencies only ----
FROM base AS build
RUN uv sync --frozen --no-install-project --no-dev

# ---- prod: no build tools or tests, and not root ----
FROM python:3.13-slim AS prod
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PATH="/opt/venv/bin:$PATH"
RUN useradd --system --uid 10001 --no-create-home cartopia \
    && mkdir -p /app/media && chown cartopia /app/media
WORKDIR /app
COPY --from=build /opt/venv /opt/venv
COPY alembic.ini ./
COPY alembic ./alembic
COPY app ./app
COPY scripts ./scripts
USER cartopia
EXPOSE 8000
# Client addresses come from the proxy named in FORWARDED_ALLOW_IPS. Metrics from all worker
# processes are combined through PROMETHEUS_MULTIPROC_DIR, which must start empty.
CMD ["sh", "-c", "export PROMETHEUS_MULTIPROC_DIR=/tmp/metrics && rm -rf /tmp/metrics && mkdir -p /tmp/metrics && exec uvicorn app.main:app --host 0.0.0.0 --port 8000 --proxy-headers --no-access-log --timeout-graceful-shutdown 20 --workers ${WEB_CONCURRENCY:-2}"]
