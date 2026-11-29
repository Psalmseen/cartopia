-- Runs once when the Postgres volume is first created (docker compose).
-- Extensions themselves are enabled by Alembic migration 0001 so they also apply to managed DBs.
CREATE DATABASE cartopia_test OWNER cartopia;
