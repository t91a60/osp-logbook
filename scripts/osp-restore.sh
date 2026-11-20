#!/bin/bash
set -euo pipefail

# Restore OSP Logbook database from a backup created by osp-backup.sh.
# Usage: osp-restore.sh <backup-file.sql.gz> [target_database_url]
# The target database must be empty or disposable.

if [ $# -lt 1 ]; then
  echo "Uzycie: $0 <backup-file.sql.gz> [DATABASE_URL]" >&2
  exit 1
fi

BACKUP_FILE="$1"
TARGET_URL="${2:-${DATABASE_URL:-}}"

if [ ! -f "$BACKUP_FILE" ]; then
  echo "Plik backupu nie istnieje: $BACKUP_FILE" >&2
  exit 1
fi

if [ -z "$TARGET_URL" ] && [ -f /etc/osp-logbook.env ]; then
  set -a
  source /etc/osp-logbook.env
  set +a
  TARGET_URL="${DATABASE_URL:-}"
fi

if [ -z "$TARGET_URL" ]; then
  echo "Brak DATABASE_URL - przerwano restore" >&2
  exit 1
fi

echo "Weryfikacja integralnosci backupu..."
gzip -t "$BACKUP_FILE"
CHECKSUM_FILE="${BACKUP_FILE}.sha256"
if [ -f "$CHECKSUM_FILE" ]; then
    echo "Weryfikacja sumy SHA-256..."
    (cd "$(dirname "$BACKUP_FILE")" && sha256sum -c "$(basename "$CHECKSUM_FILE")")
fi

TMP_SQL="$(mktemp)"
trap 'rm -f "$TMP_SQL"' EXIT
gunzip -c "$BACKUP_FILE" > "$TMP_SQL"

echo "Restore do: $TARGET_URL"
psql "$TARGET_URL" -v ON_ERROR_STOP=1 -f "$TMP_SQL"

echo "Weryfikacja po restore:"
psql "$TARGET_URL" -c "SELECT COUNT(*) AS trips FROM trips;" || true
psql "$TARGET_URL" -c "SELECT version_num FROM alembic_version;" || true

echo "Restore zakonczony. Uruchom aplikacje i sprawdz /health."