# Wdrożenie i odtwarzanie (P5)

## Wymagania

- PostgreSQL 17+ (TLS wymagane w produkcji).
- Redis 7 (opcjonalnie, cache).
- Python 3.12, Gunicorn.
- HTTPS przed publicznym wystawieniem.

## Backup

```bash
DATABASE_URL=... OSP_BACKUP_RETENTION_DAYS=30 /opt/osp-logbook/scripts/osp-backup.sh
```

Cron (codziennie 02:00):

```
0 2 * * * /opt/osp-logbook/scripts/osp-backup.sh >> /var/log/osp-backup.log 2>&1
```

## Restore (test na osobnej bazie)

```bash
/opt/osp-logbook/scripts/osp-restore.sh /mnt/backup/osp-logbook/db-20260101.sql.gz postgresql://user:pass@localhost/osp_restore
```

Weryfikacja: `/health` zwraca `OK`, `alembic_version` = aktualny head,
`SELECT COUNT(*) FROM trips`.

## Migracje

Startup uruchamia `alembic upgrade head`. Przed wdrożeniem produkcyjnym:

1. Wykonaj backup.
2. Przetestuj migrację na staging/kopii bazy.
3. Wdróż z rollback planem (przywróć backup).

## Staging

Osobna instancja + osobna baza. Nie używaj danych produkcyjnych w staging bez anonimizacji.

## Monitoring

- `/health` → 200 OK / 500 DB ERROR.
- `scripts/osp-health.sh` — status usług, dysk, pamięć.
- Logi aplikacji bez sekretów (hasła, TOTP, sesje).
