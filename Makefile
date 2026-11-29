.PHONY: up down logs migrate revision test lint format gen-api

up:            ## Start the whole stack (db, redis, migrate, api, worker, web)
	docker compose up --build -d
down:
	docker compose down
logs:
	docker compose logs -f api worker web
migrate:       ## Apply DB migrations
	docker compose run --rm migrate
revision:      ## New migration: make revision m="add users"
	cd backend && uv run alembic revision --autogenerate -m "$(m)"
test:
	cd backend && uv run pytest -q
	cd frontend && npm test
lint:
	cd backend && uv run ruff check . && uv run ruff format --check .
	cd frontend && npm run lint && npm run format:check && npm run typecheck
format:
	cd backend && uv run ruff check . --fix && uv run ruff format .
	cd frontend && npm run format
gen-api:       ## Regenerate the frontend's typed API client from FastAPI
	cd frontend && npm run gen:api
