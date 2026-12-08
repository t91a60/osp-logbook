# Contributing to OSP Logbook

## Najpierw przeczytaj

Przed zmianą kodu:
1. PRODUCT_SCOPE.md
2. [Audyt pilotażowy](docs/AUDYT_PILOTAZOWY.md)
3. SECURITY.md

## Development setup

```bash
git clone <repo-url>
cd osp-logbook
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt -r requirements-dev.txt
cp .env.example .env
set -a; . ./.env; set +a
python run.py
```

Windows:
```powershell
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt -r requirements-dev.txt
# Ustaw zmienne zgodnie z instrukcją PowerShell w README.md.
python run.py
```

## Quality gates

Minimalnie przed commitem:

```bash
ruff check backend tests app.py run.py
pyright
pytest tests/ -q
node --test tests/js/*.test.cjs
```

Dla zmian DB/repository/offline/report uruchom także właściwe testy integracyjne.

CI jest źródłem prawdy dla pełnego zestawu wymaganych kontroli.

## Architektura

- backend/domain — wyjątki/reguły domenowe bez Flask.
- backend/application — use cases i DTO.
- backend/infrastructure — repositories/cache.
- backend/routes — HTTP only.
- backend/services — usługi współdzielone.
- backend/web — session/CSRF/headers/error handling.
- backend/templates + backend/static — Jinja + PWA (pakowane w wheel).

Preferowany przepływ:
route -> use case -> repository -> DB/cache.

### Reguły

- Nie dodawaj nowego SQL do route, jeśli może trafić do repository.
- Nie dodawaj logiki biznesowej do template/JS tylko po to, aby ominąć backend validation.
- Każda ważna walidacja istnieje po stronie serwera.
- Zmiana schematu = migracja Alembic + test.
- `backend/alembic/baseline.sql` jest zamrożonym schematem rewizji 0001; nie dodawaj
  do niego przyszłych pól. Aktualizuj migrację i snapshot `schema.sql` razem.
  Testy DB sprawdzają pustą bazę, upgrade z historią oraz ponowny start.
- Dane historyczne są ważniejsze niż wygoda DELETE.
- Offline mutation musi być retry-safe/idempotent.
- Nie wykonuj dużego refactoru bez związku z zadaniem.

## Test-first dla regresji

Jeżeli naprawiasz błąd:
1. odtwórz go testem,
2. potwierdź, że test pada,
3. napraw,
4. potwierdź przejście testu i brak regresji.

Szczególnie dla:
- liczników,
- start/finish trip,
- equipment ownership,
- soft-delete/retire,
- auth/admin,
- offline retry,
- raportów.

## Commity

Conventional commits:
- feat:
- fix:
- refactor:
- test:
- docs:
- chore:

Preferuj małe, logiczne commity.

Nie mieszaj automatycznego formatowania całego repo z funkcjonalną zmianą.

## Branching

Dla większych zmian używaj feature branch. Nie zakładaj na sztywno jednej nazwy typu hermes-10-10-improvements.

Przykłady:
- feat/trip-lifecycle
- feat/offline-sync-v2
- fix/equipment-history
- feat/psp-report

## Definition of done dla zadania

- zachowanie zgodne z PRODUCT_SCOPE.md,
- testy,
- Ruff,
- Pyright,
- migracja jeśli potrzebna,
- brak regresji historii danych,
- aktualizacja dokumentacji, jeśli zmienił się kontrakt produktu/API.
