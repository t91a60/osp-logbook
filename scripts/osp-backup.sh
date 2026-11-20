#!/bin/bash
set -euo pipefail

DATE=$(date +%Y%m%d-%H%M%S)
BACKUP_DIR=/mnt/backup/osp-logbook
mkdir -p "$BACKUP_DIR"
chmod 700 "$BACKUP_DIR"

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

BACKUP_FILE="$BACKUP_DIR/db-$DATE.sql.gz"
TMP_FILE="$(mktemp "${BACKUP_FILE}.tmp.XXXXXX")"
trap 'rm -f "$TMP_FILE"' EXIT

pg_dump --format=plain --no-owner "$DATABASE_URL" | gzip -c > "$TMP_FILE"
gzip -t "$TMP_FILE"
test -s "$TMP_FILE"

chmod 600 "$TMP_FILE"
mv "$TMP_FILE" "$BACKUP_FILE"
chmod 600 "$BACKUP_FILE"
sha256sum "$BACKUP_FILE" > "$BACKUP_FILE.sha256"

find "$BACKUP_DIR" -name "*.sql.gz" -mtime +"$RETENTION_DAYS" -delete
find "$BACKUP_DIR" -name "*.sha256" -mtime +"$RETENTION_DAYS" -delete

echo "Backup utworzony: $BACKUP_DIR/db-$DATE.sql.gz"
