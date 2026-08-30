# OSP Logbook

Internal vehicle logbook application for a volunteer fire brigade (OSP). Tracks trips, fuel, maintenance, and equipment for fire trucks.

## Requirements

- Python >= 3.12
- PostgreSQL 17
- Redis 7 (for rate limiting in production)

## Quick Start (Development)

```bash
pip install -r requirements.txt -r requirements-dev.txt
cp .env.example .env  # edit with your settings
python run.py
```

Open http://localhost:5000. Login with `admin` / the password you set in `BOOTSTRAP_ADMIN_PASSWORD`.

## Quick Start (Production)

```bash
docker build -t osp-logbook .
docker run -p 5000:5000 \
  -e SECRET_KEY=your-secret \
  -e DATABASE_URL=postgresql://... \
  -e RATELIMIT_STORAGE_URI=redis://... \
  osp-logbook
```

Or deploy to [Render.com](https://render.com) using the included `render.yaml`.

## Environment Variables

See [`.env.example`](.env.example) for all variables. Required:

| Variable | Description |
|----------|-------------|
| `SECRET_KEY` | Flask session signing key |
| `DATABASE_URL` | PostgreSQL connection string |
| `BOOTSTRAP_ADMIN_PASSWORD` | Initial admin password (first run only) |

## Testing

```bash
pip install -r requirements-dev.txt
pytest tests/ -v
```

Integration tests require Docker (testcontainers). Run with:

```bash
pytest tests/integration/ -v
```

## API

Interactive spec: **`/api/openapi.json`** (OpenAPI 3.0). JSON API (cookie session + CSRF via `X-CSRF-Token` header or `_csrf_token` form field):

| Metoda | Ścieżka | Opis |
|--------|---------|------|
| GET | `/health` | Health check (bez auth) |
| GET | `/api/openapi.json` | Spec OpenAPI (bez auth) |
| GET | `/api/vehicle/<vid>/last_km` | Ostatni odczyt licznika pojazdu |
| GET | `/api/vehicle/<vid>/equipment` | Sprzęt pojazdu |
| GET | `/api/quick-status` | Status pojazdów dla pulpitu |
| GET | `/api/drivers` | Słownik kierowców |
| GET | `/api/search?q=...` | Wyszukiwanie w rejestrach |
| GET | `/api/history/<table>/<record_id>` | Historia zmian rekordu |
| POST | `/api/trips` | Dodaj wyjazd (JSON) |
| POST | `/api/fuel` | Dodaj tankowanie (JSON) |
| POST | `/api/maintenance` | Dodaj wpis serwisowy (JSON) |
| POST | `/api/quick-fuel` | Szybkie tankowanie |
| POST | `/api/quick-maintenance` | Szybki wpis serwisowy |
| POST | `/api/import/csv` | Import CSV (multipart) |

Interfejs użytkownika to strony serwerowe (session + CSRF). Wszystkie endpointy `/api/*` wymagają logowania i point-rate-limit (Flask-Limiter).

## Architecture

```
app.py                    → Flask application factory
backend/
  application/            → Use cases (business logic)
  infrastructure/
    repositories/         → Data access (raw SQL, psycopg2)
    cache/                → Redis + in-memory fallback
  services/               → Audit logging, cache orchestration
  routes/                 → HTTP handlers (Flask blueprints)
  schemas/                → Form validation (frozen dataclasses)
  domain/                 → Exception hierarchy
  web/                    → Session security, CSRF, CSP, error handlers
  db.py                   → Connection pool, migrations, init
  config.py               → Environment-based configuration
tests/                    → Unit + integration tests
templates/                → Jinja2 HTML templates
static/                   → JS, CSS, Service Worker (PWA)
```

## License

MIT — see [LICENSE](LICENSE).
