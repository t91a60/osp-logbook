#!/bin/bash
set -euo pipefail

DATE=$(date +%Y%m%d)
BACKUP_DIR=/mnt/backup/osp-logbook
mkdir -p "$BACKUP_DIR"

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

pg_dump "$DATABASE_URL" | gzip > "$BACKUP_DIR/db-$DATE.sql.gz"
sha256sum "$BACKUP_DIR/db-$DATE.sql.gz" > "$BACKUP_DIR/db-$DATE.sql.gz.sha256"

find "$BACKUP_DIR" -name "*.sql.gz" -mtime +"$RETENTION_DAYS" -delete
find "$BACKUP_DIR" -name "*.sha256" -mtime +"$RETENTION_DAYS" -delete

echo "Backup utworzony: $BACKUP_DIR/db-$DATE.sql.gz"
