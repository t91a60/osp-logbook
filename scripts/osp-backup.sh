#!/bin/bash
set -euo pipefail
umask 077

if [ -z "${DATABASE_URL:-}" ] && [ -f /etc/osp-logbook.env ]; then
  set -a
  source /etc/osp-logbook.env
  set +a
fi

if [ -z "${DATABASE_URL:-}" ]; then
  echo "Brak DATABASE_URL - przerwano backup" >&2
  exit 1
fi

RETENTION_DAYS="${OSP_BACKUP_RETENTION_DAYS:-30}"
if ! [[ "$RETENTION_DAYS" =~ ^[1-9][0-9]*$ ]]; then
  echo "OSP_BACKUP_RETENTION_DAYS musi być dodatnią liczbą dni." >&2
  exit 1
fi

BACKUP_DIR="${OSP_BACKUP_DIR:-/mnt/backup/osp-logbook}"
mkdir -p "$BACKUP_DIR"
chmod 700 "$BACKUP_DIR"
BACKUP_DIR="$(cd "$BACKUP_DIR" && pwd)"
DATE=$(date -u +%Y%m%d-%H%M%S)
ID="$(mktemp -d "$BACKUP_DIR/.backup-$DATE-XXXXXX")"
trap 'rm -rf -- "$ID"' EXIT
SUFFIX="${ID##*-}"
NAME="db-$DATE-$SUFFIX.sql.gz"
BACKUP_FILE="$BACKUP_DIR/$NAME"

pg_dump --format=plain --no-owner --no-acl --dbname="$DATABASE_URL" | gzip -c > "$ID/$NAME"
gzip -t "$ID/$NAME"
test -s "$ID/$NAME"
(cd "$ID" && sha256sum "$NAME" > "$NAME.sha256")

mv -- "$ID/$NAME.sha256" "$BACKUP_FILE.sha256"
mv -- "$ID/$NAME" "$BACKUP_FILE"

find "$BACKUP_DIR" -maxdepth 1 -type f \
  \( -name "db-????????-??????-*.sql.gz" -o -name "db-????????-??????-*.sql.gz.sha256" \) \
  -mtime +"$RETENTION_DAYS" -delete

echo "Backup utworzony: $BACKUP_FILE"
