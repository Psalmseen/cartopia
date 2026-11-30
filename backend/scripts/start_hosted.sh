#!/bin/sh
# Starts the API where there's no separate worker service or release step, such as free hosting
# (see docs/RENDER_STAGING.md): migrate, run the background worker beside the API, serve.
set -e

alembic upgrade head

# Restarted if it ever stops, so scheduled jobs keep running.
(
  while true; do
    arq app.workers.settings.WorkerSettings || true
    echo "worker stopped; starting it again in 5 seconds" >&2
    sleep 5
  done
) &

# One process, to fit in 512 MB. The visitor's address comes from the web server, not from
# proxy headers (see GatewayMiddleware).
exec uvicorn app.main:app --host 0.0.0.0 --port "${PORT:-8000}" --no-access-log \
  --timeout-graceful-shutdown 20
