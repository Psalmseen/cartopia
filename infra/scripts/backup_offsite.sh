#!/bin/sh
# Nightly: dump the live database, encrypt it, copy it to a private S3-compatible bucket
# (e.g. Backblaze B2) and delete copies older than 30 days. For the single-server setup, where
# the database is inside Docker and the GitHub backup workflow cannot reach it.
#
#   25 1 * * *  cd /srv/cartopia && sh infra/scripts/backup_offsite.sh >> /var/log/cartopia-offsite.log 2>&1
#
# Needs these in infra/.env.backup (chmod 600), never in the repository:
#   BACKUP_PASSPHRASE  BACKUP_S3_ENDPOINT  BACKUP_S3_REGION  BACKUP_S3_BUCKET
#   BACKUP_S3_KEY_ID   BACKUP_S3_KEY
# Restore with infra/scripts/restore_backup.sh.
set -eu
cd "$(dirname "$0")/../.."
ENV_FILE="${ENV_FILE:-infra/.env.production}"
set -a; . "${BACKUP_ENV:-infra/.env.backup}"; set +a
: "${BACKUP_PASSPHRASE:?}" "${BACKUP_S3_ENDPOINT:?}" "${BACKUP_S3_REGION:?}" "${BACKUP_S3_BUCKET:?}" "${BACKUP_S3_KEY_ID:?}" "${BACKUP_S3_KEY:?}"
compose() { docker compose -f infra/compose.prod.yml --env-file "$ENV_FILE" "$@"; }
aws() {
  docker run --rm -e AWS_ACCESS_KEY_ID="$BACKUP_S3_KEY_ID" -e AWS_SECRET_ACCESS_KEY="$BACKUP_S3_KEY" \
    -e AWS_DEFAULT_REGION="$BACKUP_S3_REGION" -v "$PWD/.offsite:/data" -w /data \
    amazon/aws-cli --endpoint-url "$BACKUP_S3_ENDPOINT" "$@"
}

umask 077
mkdir -p .offsite
stamp=$(date -u +%Y-%m-%dT%H%MZ)
file="cartopia-$stamp.dump.enc"
trap 'rm -f .offsite/plain.dump .offsite/cartopia-*.dump.enc' EXIT

compose exec -T db pg_dump -U cartopia -d cartopia -Fc --no-owner --no-privileges > .offsite/plain.dump
[ "$(wc -c < .offsite/plain.dump)" -gt 20000 ] || { echo "Dump is too small to be real" >&2; exit 1; }
BACKUP_PASSPHRASE="$BACKUP_PASSPHRASE" openssl enc -aes-256-cbc -pbkdf2 -iter 600000 -salt \
  -pass env:BACKUP_PASSPHRASE -in .offsite/plain.dump -out ".offsite/$file"
aws s3 cp "$file" "s3://$BACKUP_S3_BUCKET/backups/$file" --only-show-errors
aws s3 ls "s3://$BACKUP_S3_BUCKET/backups/$file"

cutoff=$(date -u -d '30 days ago' +%Y-%m-%d)
aws s3 ls "s3://$BACKUP_S3_BUCKET/backups/" | awk '{print $4}' | grep -E '^cartopia-[0-9]{4}-[0-9]{2}-[0-9]{2}T' | while read -r name; do
  day=${name#cartopia-}; day=${day%%T*}
  if [ "$day" \< "$cutoff" ]; then aws s3 rm "s3://$BACKUP_S3_BUCKET/backups/$name" --only-show-errors; fi
done
echo "Offsite backup done: $file"
