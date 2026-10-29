# OSP Logbook

OSP Logbook is a mobile-oriented vehicle and equipment logbook for volunteer fire departments. It records trips, odometer readings, drivers, equipment use, fuel and maintenance, and provides reporting views.

**Status: preparation for a production pilot.** The current code includes authentication, PWA/offline components, PostgreSQL/Redis integration and automated checks. The trip lifecycle, offline synchronization and historical reporting still have open requirements. Do not treat the default branch as a finished production release.

## Current capabilities and limits

The application includes vehicle and equipment administration, trip records, fuel and maintenance entries, audit logging, reports and a cookie-session API. Authentication includes password hashing, TOTP/MFA, login lockout and CSRF checks.

The following remain pilot requirements, rather than guarantees of the current implementation:

- One physical trip represented by one record through ACTIVE to COMPLETED.
- Required start/end odometer readings in the normal workflow.
- One idempotent offline queue, with retry safety and user ownership.
- Preserved equipment history and complete equipment-use reporting.
- Tested backup/restore and offline behavior on real devices.

See [HERMES_PLAN.md](HERMES_PLAN.md) for the current work plan and [SECURITY.md](SECURITY.md) for known security blockers. Existing offline components do not establish complete offline reliability.

## Technology

- Python 3.12+, Flask, Jinja2 and vanilla JavaScript.
- PostgreSQL; CI and integration tests use PostgreSQL 17.
- Redis for caching and production rate limiting; CI uses Redis 7.
- psycopg2/raw SQL, Alembic, Flask-Limiter and PyOTP.
- Gunicorn, Docker and GitHub Actions.
- pytest, Ruff and Pyright.

## Local setup

Use a disposable development database, Python 3.12+, PostgreSQL and the `psql` client. Redis is needed when configured for rate limiting or cache; production requires a Redis-backed limiter.

From a checked-out repository, using Bash:

```bash
python -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt -r requirements-dev.txt
python -m pip install ruff pyright
cp .env.example .env
```

Edit `.env` with a strong, unique `SECRET_KEY`, the URL of your development PostgreSQL database and an initial administrator password. Replace all sample credentials. For local HTTP, use `FLASK_ENV=development` and `OSP_USE_HTTPS=0`; configure Redis URLs for your own local services when using Redis.

**The application reads process environment variables; copying `.env` alone does not load them.** Export the reviewed configuration before running Python:

```bash
set -a
. ./.env
set +a

# The database must already exist. Initialize a new, disposable database:
psql "$DATABASE_URL" -v ON_ERROR_STOP=1 -f schema.sql

python run.py
```

Open `http://localhost:5000` and sign in with the administrator credentials you configured. Set `PORT` to change the development port. The development server binds all interfaces; use it only in your development environment.

On Windows PowerShell, activate with `.\.venv\Scripts\Activate.ps1`, copy the example with `Copy-Item .env.example .env`, and set the reviewed values in `$env:SECRET_KEY`, `$env:DATABASE_URL` and the other applicable variables before running the same Python commands. PowerShell does not export a dotenv file automatically.

The checked-in schema contains a seed user. Inspect and replace seeded authentication data before any shared deployment. `BOOTSTRAP_ADMIN_PASSWORD` creates a configured administrator when absent; resetting an existing account requires the explicit `BOOTSTRAP_ADMIN_FORCE_RESET=1` setting. Remove first-run bootstrap credentials after provisioning.

For existing databases, review [alembic/](alembic/) and [backend/migrations/](backend/migrations/) before applying changes. Do not replay initialization scripts over operational data or assume Alembic automatically uses `DATABASE_URL`; its connection configuration is in `alembic.ini`.

## Environment configuration

[.env.example](.env.example) documents the available deployment settings. Keep its real replacement values outside Git.

| Variable | Role |
| --- | --- |
| `SECRET_KEY` | Required Flask session secret |
| `DATABASE_URL` | Required PostgreSQL connection URL |
| `BOOTSTRAP_ADMIN_PASSWORD` | Initial administrator provisioning; not required for normal startup after provisioning |
| `BOOTSTRAP_ADMIN_USERNAME`, `BOOTSTRAP_ADMIN_DISPLAY_NAME` | Optional provisioning identity |
| `RATELIMIT_STORAGE_URI` | Flask-Limiter backend; Redis is required in production |
| `REDIS_URL` | Optional Redis application cache |
| `FLASK_ENV` | Selects development or production configuration |
| `OSP_USE_HTTPS` | Enables HTTPS behavior for development/session configuration |
| `SESSION_COOKIE_NAME` | Overrides the session cookie name |
| `OSP_SSL_CERT`, `OSP_SSL_KEY` | Optional local HTTPS certificate paths |
| `GUNICORN_WORKERS`, `GUNICORN_THREADS` | Gunicorn process settings |

Production configuration enforces secure cookies and rejects a missing or in-memory rate-limit backend. Review HTTPS, trusted-proxy handling, secrets, backups and the security blockers before deploying. `python run.py` is a development command; the repository includes [Gunicorn configuration](gunicorn.conf.py), a [Dockerfile](Dockerfile) and deployment examples.

## Usage and API

Use the browser interface to manage vehicles and equipment, enter trips and fuel, track maintenance, and open reporting views. Validate reports against the actual operational workflow before relying on them.

- `/health` checks database availability.
- `/api/openapi.json` serves the current OpenAPI description.
- Browser/API mutations use cookie sessions and CSRF protection. Endpoint behavior may change as the trip and offline workflows are completed.

Do not include real operational records, credentials or personal data in examples, test fixtures or issue reports.

## Development checks

With the development environment activated:

```bash
ruff check backend tests app.py run.py
pyright
pytest tests/ --ignore=tests/integration -q
```

The non-integration tests mock database operations in many paths; they do not verify SQL correctness. Integration tests use Testcontainers to start PostgreSQL and Redis and require a working Docker daemon:

```bash
pytest tests/integration/ -q
```

The full [CI workflow](.github/workflows/ci.yml) also checks coverage and builds the container image. Follow [CONTRIBUTING.md](CONTRIBUTING.md) for the development workflow.

## Architecture and layout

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

| Path | Responsibility |
| --- | --- |
| `backend/application/` | Business use cases |
| `backend/infrastructure/` | Repositories and cache |
| `backend/routes/` | HTTP routes |
| `backend/services/` | Shared audit/cache services |
| `backend/web/` | Sessions, CSRF, headers and error handling |
| `templates/`, `static/` | Jinja interface, assets and offline components |
| `tests/` | Unit and integration tests |
| `alembic/` | Versioned database migrations |

## Troubleshooting

- **Missing SECRET_KEY or DATABASE_URL:** export the reviewed values into the process environment; the app does not load `.env` on its own.
- **Missing tables or failed admin provisioning:** confirm the selected development database exists and its schema is initialized.
- **Production refuses to start:** provide a Redis-backed `RATELIMIT_STORAGE_URI`; `memory://` is rejected.
- **Login does not persist over local HTTP:** use development configuration with local HTTPS disabled, or configure working HTTPS.
- **Integration tests cannot start containers:** check Docker availability; database mocks are not a substitute for those tests.

## Project documentation

Read [PRODUCT_SCOPE.md](PRODUCT_SCOPE.md), [AGENTS.md](AGENTS.md), [HERMES_PLAN.md](HERMES_PLAN.md), [SECURITY.md](SECURITY.md) and [CONTRIBUTING.md](CONTRIBUTING.md) before changing behavior. [RED_TEAM_AUDIT.md](RED_TEAM_AUDIT.md) is historical; [PLAN_DOMKNIECIE_KODU.md](PLAN_DOMKNIECIE_KODU.md) points to the current plan.

The intended future deployment model is one application instance, database, secret set and backup set per department. Shared multi-tenant operation is outside the current scope.

## License

MIT. See [LICENSE](LICENSE).
