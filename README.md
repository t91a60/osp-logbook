# OSP Logbook

OSP Logbook to mobile-first, offline-capable elektroniczna książka ewidencji pojazdów i sprzętu OSP.

Projekt ma uprościć rejestrowanie wyjazdów, liczników, kierowców, użycia sprzętu,
tankowań i serwisu oraz przygotowywanie raportów.

## Status projektu

Projekt jest w fazie przygotowania do pilotażu produkcyjnego.

Cykl `ACTIVE → COMPLETED` aktualizuje jeden rekord. Jeżeli formularz wyjazdu został
wcześniej otwarty, może zapisać operację lokalnie i wysłać ją po odzyskaniu połączenia.
Paliwo i serwis wymagają połączenia. Nowe prywatne strony nie są otwierane z pamięci
podręcznej bez sieci. Zobacz [audyt pilotażowy](docs/AUDYT_PILOTAZOWY.md) oraz
[instrukcję wdrożenia](docs/DEPLOYMENT.md). Nie traktuj tej wersji jako gotowej do
zastąpienia dotychczasowej ewidencji.

## Dokumentacja dla agentów/developerów

Czytaj w kolejności: [zakres produktu](PRODUCT_SCOPE.md),
[audyt pilotażowy](docs/AUDYT_PILOTAZOWY.md),
[bezpieczeństwo](SECURITY.md) i [współtworzenie](CONTRIBUTING.md).

## Stack

- Python >= 3.12
- Flask
- Jinja2 + vanilla JavaScript
- PWA / Service Worker
- PostgreSQL 17
- Redis 7
- psycopg2
- Alembic
- Flask-Limiter
- PyOTP / TOTP MFA
- Docker / Gunicorn
- GitHub Actions
- pytest / Ruff / Pyright

## Development

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt -r requirements-dev.txt
cp .env.example .env
set -a; . ./.env; set +a
python run.py
```

Windows PowerShell:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt -r requirements-dev.txt
Copy-Item .env.example .env
Get-Content .env | Where-Object { $_ -match '^[A-Z_]+=' } | ForEach-Object {
  $key, $value = $_ -split '=', 2
  Set-Item -Path "Env:$key" -Value $value
}
python run.py
```

Open:

```text
http://localhost:5000
```

## Required environment variables

See .env.example.

Minimum:

- SECRET_KEY
- DATABASE_URL
- BOOTSTRAP_ADMIN_PASSWORD (tylko przy tworzeniu pierwszego administratora)

Production additionally requires Redis-backed rate limiting, a random `SECRET_KEY`
of at least 32 characters, and a bootstrap password of at least 16 characters
when provided. Set up HTTPS at the trusted proxy before enabling access.

## Tests

```bash
ruff check backend tests app.py run.py
pyright
pytest tests/ -q
node --test tests/js/*.test.cjs
```

Integration tests use Docker by default or existing disposable services supplied
as `OSP_TEST_POSTGRES_DSN` and `OSP_TEST_REDIS_URL`. **Never point these
variables at a live or staging database:** integration fixtures create, modify
and remove data. The restore test also requires `pg_dump` and `psql`.

Without Docker, run `pytest tests/ --ignore=tests/integration -q`. The 85%
coverage gate is enforced in CI over the full suite (including integration
tests), so a unit-only run can show a lower percentage.

### Database initialization and upgrades

Application startup runs `alembic upgrade head` before initializing the admin
account. An empty database is created from the frozen `backend/alembic/baseline.sql`
by revision 0001 and then upgraded through every subsequent migration.
`schema.sql` is a current schema snapshot, not the migration baseline. Existing
databases created from the snapshot can run the same upgrade chain without
stamping or skipping revisions. Repeat startup does not recreate records or
reset an existing admin password.

`alembic_version` is the authoritative migration version. The older
`schema_version` table is retained for compatibility and diagnostics.
Production startup aborts on migration or required admin initialization failure.

The connection pool requires TLS by default and honors an explicit `sslmode`
in `DATABASE_URL`, including `verify-full`. Disposable local integration
databases use `sslmode=disable`; use a TLS-enabled DSN for deployment.

## Current architecture

```text
Browser / PWA
    |
Flask routes
    |
Application use cases
    |
Repositories / services
    |
PostgreSQL + Redis
```

Important folders:

```text
backend/application/              business use cases
backend/infrastructure/           repositories + cache
backend/routes/                   Flask HTTP layer
backend/services/                 audit/cache services
backend/web/                      session, CSRF, CSP, errors
backend/templates/                Jinja UI
backend/static/                   JS/CSS/PWA/service worker
backend/alembic/                  DB migrations
tests/                            unit + integration tests
```

## API

OpenAPI:

```text
/api/openapi.json
```

The UI uses cookie sessions and CSRF. API mutation behavior is still being evolved as part of the trip/offline production work; consult current code/OpenAPI instead of assuming old endpoint semantics will remain unchanged.

## Production model

For future deployments to other OSP units, the preferred model is:

- one codebase,
- configurable unit profile,
- separate app instance per OSP,
- separate database per OSP,
- separate secrets/backups per OSP.

A shared multi-tenant SaaS database is explicitly out of scope for now.

## License

MIT — see LICENSE.
