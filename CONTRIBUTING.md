# Contributing to OSP Logbook

## Development Setup

```bash
git clone <repo-url>
cd osp-logbook
python -m venv .venv
source .venv/bin/activate  # or .venv\Scripts\activate on Windows
pip install -r requirements.txt -r requirements-dev.txt
cp .env.example .env
```

## Running Tests

```bash
pytest tests/ -v                    # unit tests
pytest tests/integration/ -v        # integration (requires Docker)
```

## Code Style

- **Formatter:** black (line-length=100)
- **Linter:** ruff (E/F/I/UP/B/SIM)
- **Type checker:** mypy (strict mode)
- **Python:** 3.12+

Run before committing:

```bash
ruff check backend tests
ruff format backend tests
mypy backend
```

## Architecture

The project follows Clean Architecture:

- **Domain** (`backend/domain/`) — exceptions only
- **Application** (`backend/application/`) — use cases, DTOs (frozen dataclasses)
- **Infrastructure** (`backend/infrastructure/`) — repositories (raw SQL), cache
- **Routes** (`backend/routes/`) — Flask blueprints, HTTP layer
- **Services** (`backend/services/`) — audit, cache orchestration

Rules:
- No Flask imports in `application/` or `domain/`
- No direct SQL in `routes/` — use repositories via use cases
- All user input validated before reaching use cases

## Database

- Schema managed by `schema.sql` + Alembic migrations
- Raw SQL with psycopg2 (no ORM)
- Run `alembic upgrade head` after pulling schema changes

## Commit Messages

Use conventional commits: `feat:`, `fix:`, `refactor:`, `test:`, `docs:`, `chore:`
