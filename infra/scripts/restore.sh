#!/bin/sh
# Replaces the live database and uploaded files with a backup. Everything newer is lost.
#   sh infra/scripts/restore.sh backups/db-<time>.dump backups/media-<time>.tar.gz
set -eu
[ $# -eq 2 ] && [ -f "$1" ] && [ -f "$2" ] || { echo "Usage: $0 <db dump> <media archive>" >&2; exit 2; }
db=$(cd "$(dirname "$1")" && pwd)/$(basename "$1")
media=$(cd "$(dirname "$2")" && pwd)/$(basename "$2")
cd "$(dirname "$0")/../.."
ENV_FILE="${ENV_FILE:-infra/.env.production}"
compose() { docker compose -f infra/compose.prod.yml --env-file "$ENV_FILE" "$@"; }

printf 'This replaces all live data with %s. Type "restore" to continue: ' "$(basename "$db")"
read -r answer
[ "$answer" = restore ] || { echo "Stopped. Nothing was changed."; exit 1; }

compose stop api worker web
compose exec -T db pg_restore -U cartopia -d cartopia --clean --if-exists --no-owner --single-transaction < "$db"
compose run --rm --no-deps -T api sh -c 'find /app/media -mindepth 1 -delete && tar -C /app/media -xzf -' < "$media"
compose up -d
echo "Restored."
