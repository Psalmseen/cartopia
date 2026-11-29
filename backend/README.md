# Cartopia API

FastAPI backend. See the root [README](../README.md) for setup.

- App: `app/main.py`, routes under `app/api/v1`
- Migrations: `alembic/` (`uv run alembic upgrade head`)
- Worker: `uv run arq app.workers.settings.WorkerSettings`
- Tests: `uv run pytest`
