# OSP Logbook

OSP Logbook to mobile-first, offline-capable elektroniczna książka ewidencji pojazdów i sprzętu OSP.

Pierwszym i referencyjnym wdrożeniem jest OSP Międzyrzecze. Projekt ma uprościć rejestrowanie wyjazdów, liczników, kierowców, użycia sprzętu, tankowań i serwisu oraz przygotowywanie późniejszych raportów.

## Status projektu

Projekt jest w fazie przygotowania do pilotażu produkcyjnego.

Aktualny kod ma rozbudowane podstawy bezpieczeństwa, PWA/offline, PostgreSQL/Redis, CI i testy, ale przed codziennym użyciem muszą zostać domknięte kluczowe elementy opisane w HERMES_PLAN.md, przede wszystkim:
- jeden wyjazd = jeden rekord ACTIVE -> COMPLETED,
- obowiązkowy licznik start/koniec w normalnym flow,
- jedna idempotentna kolejka offline,
- integralność historii sprzętu,
- pełne raportowanie użycia sprzętu,
- test backup/restore i real-device offline tests.

Nie traktuj obecnego main jako finalnego production-ready release.

## Dokumentacja dla agentów/developerów

Czytaj w kolejności:
1. PRODUCT_SCOPE.md — zakres produktu i reguły domenowe.
2. AGENTS.md — zasady pracy agentów.
3. HERMES_PLAN.md — aktualna roadmapa.
4. SECURITY.md — bezpieczeństwo i blokery.
5. CONTRIBUTING.md — development workflow.

RED_TEAM_AUDIT.md pozostaje historycznym audytem. PLAN_DOMKNIECIE_KODU.md jest dokumentem archiwalnym wskazującym na aktualną roadmapę.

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
python run.py
```

Windows PowerShell:
```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt -r requirements-dev.txt
Copy-Item .env.example .env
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
- BOOTSTRAP_ADMIN_PASSWORD

Production additionally requires Redis-backed rate limiting and secure deployment configuration.

## Tests

```bash
ruff check backend tests app.py run.py
pyright
pytest tests/ -q
```

Integration tests require PostgreSQL/Redis/Docker according to the test configuration.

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
templates/                        Jinja UI
static/                           JS/CSS/PWA/service worker
tests/                            unit + integration tests
alembic/                          DB migrations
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
