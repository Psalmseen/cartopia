#!/bin/sh
# Backs up the live database and uploaded files into ./backups (or $BACKUP_DIR).
# Run daily from cron, and copy the results to another machine:
#   15 1 * * *  cd /srv/cartopia && sh infra/scripts/backup.sh >> /var/log/cartopia-backup.log 2>&1
set -eu
cd "$(dirname "$0")/../.."
ENV_FILE="${ENV_FILE:-infra/.env.production}"
DIR="${BACKUP_DIR:-backups}"
KEEP_DAYS="${KEEP_DAYS:-14}"
compose() { docker compose -f infra/compose.prod.yml --env-file "$ENV_FILE" "$@"; }

umask 077 # backups hold personal data and identity documents
mkdir -p "$DIR"
stamp=$(date -u +%Y%m%dT%H%M%SZ)

# Written under a temporary name, so a failed run never looks like a good backup.
compose exec -T db pg_dump -U cartopia -d cartopia -Fc > "$DIR/db-$stamp.dump.part"
mv "$DIR/db-$stamp.dump.part" "$DIR/db-$stamp.dump"
compose exec -T api tar -C /app/media -czf - . > "$DIR/media-$stamp.tar.gz.part"
mv "$DIR/media-$stamp.tar.gz.part" "$DIR/media-$stamp.tar.gz"

find "$DIR" -type f \( -name 'db-*' -o -name 'media-*' \) -mtime +"$KEEP_DAYS" -delete
echo "Backed up: $DIR/db-$stamp.dump and $DIR/media-$stamp.tar.gz"
