#!/bin/sh
# Decrypt a downloaded backup and load it into a database. Use a NEW, empty database.
#
#   BACKUP_PASSPHRASE=... infra/scripts/restore_backup.sh cartopia-2026-12-03T0217Z.dump.enc postgresql://user:pass@host/db
#
# Needs openssl and pg_restore (version the same as, or newer than, the database that was dumped).
set -eu
[ $# -eq 2 ] || { echo "usage: restore_backup.sh <file.dump.enc> <target database url>" >&2; exit 2; }
: "${BACKUP_PASSPHRASE:?Set BACKUP_PASSPHRASE to the passphrase the backup was made with}"
tmp=$(mktemp)
trap 'rm -f "$tmp"' EXIT
openssl enc -d -aes-256-cbc -pbkdf2 -iter 600000 -pass env:BACKUP_PASSPHRASE -in "$1" -out "$tmp"
pg_restore --no-owner --no-privileges --dbname "$2" "$tmp"
echo "Restored. Point DATABASE_URL at the new database and restart the API."
