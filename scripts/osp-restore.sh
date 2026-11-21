#!/bin/bash
set -euo pipefail

# Restore a trusted OSP backup into a separate, empty PostgreSQL database.
if [ "$#" -lt 1 ] || [ "$#" -gt 2 ]; then
  echo "Użycie: $0 <backup.sql.gz> [testowy DSN]" >&2
  exit 1
fi

BACKUP_FILE="$1"
TARGET_URL="${2:-${OSP_RESTORE_DATABASE_URL:-}}"
if [ -z "$TARGET_URL" ]; then
  echo "Podaj osobny cel odtwarzania, np. OSP_RESTORE_DATABASE_URL." >&2
  exit 1
fi
if [ "$TARGET_URL" = "${DATABASE_URL:-}" ]; then
  echo "Cel odtwarzania nie może być bieżącym DATABASE_URL." >&2
  exit 1
fi
if [ ! -f "$BACKUP_FILE" ] || [ ! -f "$BACKUP_FILE.sha256" ]; then
  echo "Wymagane są plik backupu i odpowiadający mu plik .sha256." >&2
  exit 1
fi

read -r EXPECTED _ < "$BACKUP_FILE.sha256"
ACTUAL="$(sha256sum < "$BACKUP_FILE")"
if ! [[ "$EXPECTED" =~ ^[[:xdigit:]]{64}$ ]] || [ "$EXPECTED" != "${ACTUAL%% *}" ]; then
  echo "Suma SHA-256 nie pasuje do backupu." >&2
  exit 1
fi
gzip -t -- "$BACKUP_FILE"

# Guard, dump and verification share one transaction. A failed restore leaves
# no partial schema behind. Use the same lock as application migrations.
PREFLIGHT='
SELECT pg_advisory_xact_lock(6283098804138614201);
DO $$ BEGIN
  IF EXISTS (
    SELECT 1 FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
    WHERE n.nspname NOT IN ('"'"'information_schema'"'"', '"'"'pg_catalog'"'"')
      AND n.nspname NOT LIKE '"'"'pg_%'"'"' AND c.relkind IN ('"'"'r'"'"', '"'"'p'"'"', '"'"'v'"'"', '"'"'m'"'"', '"'"'f'"'"', '"'"'S'"'"')
  ) THEN
    RAISE EXCEPTION '"'"'Cel odtwarzania nie jest pusty'"'"';
  END IF;
END $$;'
echo "Odtwarzam zweryfikowane archiwum w osobnej bazie."
gzip -dc -- "$BACKUP_FILE" | psql -X --single-transaction --set=ON_ERROR_STOP=1 \
  --dbname="$TARGET_URL" --command="$PREFLIGHT" --file=- \
  --command='SELECT COUNT(*) AS trips FROM public.trips; SELECT version_num FROM public.alembic_version;'
echo "Odtwarzanie zakończone. Sprawdź dane i uruchom instancję testową."
