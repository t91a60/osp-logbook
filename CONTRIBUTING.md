# Współtworzenie OSP Logbook

Dziękujemy za chęć pomocy przy OSP Logbook. Ten dokument opisuje, jak przygotować
środowisko, jakie kontrole jakości obowiązują i jak zgłaszać zmiany.

## Najpierw przeczytaj

Przed zmianą kodu przeczytaj:

1. [Zakres produktu](PRODUCT_SCOPE.md)
2. [Audyt pilotażowy](docs/AUDYT_PILOTAZOWY.md)
3. [Bezpieczeństwo](SECURITY.md)

## Przygotowanie środowiska

Linux / macOS:

```bash
git clone https://github.com/t91a60/osp-logbook.git
cd osp-logbook
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt -r requirements-dev.txt
cp .env.example .env
set -a; . ./.env; set +a
python run.py
```

Windows PowerShell:

```powershell
git clone https://github.com/t91a60/osp-logbook.git
cd osp-logbook
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt -r requirements-dev.txt
Copy-Item .env.example .env
# Ustaw zmienne zgodnie z instrukcją PowerShell w README.md.
python run.py
```

Do uruchomienia potrzebna jest baza PostgreSQL wskazana w `DATABASE_URL`.
Opis zmiennych środowiskowych: [Konfiguracja w README](README.md#konfiguracja).

## Kontrola jakości

Minimalny zestaw przed commitem:

```bash
ruff check backend tests app.py run.py wsgi.py
ruff format --check backend tests app.py run.py wsgi.py
pyright
pytest tests/ -q
node --test tests/js/*.test.cjs
```

Dla zmian w bazie danych, repozytoriach, trybie offline lub raportach uruchom także
odpowiednie testy integracyjne (`tests/integration/`).

Źródłem prawdy o pełnym zestawie wymaganych kontroli jest CI
([`.github/workflows/ci.yml`](.github/workflows/ci.yml)): Ruff, Pyright, `pip-audit`,
testy JavaScript, pytest z progiem pokrycia 85% oraz budowa obrazu Docker.

## Architektura

- `backend/domain/`: wyjątki i reguły domenowe, bez zależności od Flask.
- `backend/application/`: use case'y i DTO.
- `backend/infrastructure/`: repozytoria i cache.
- `backend/routes/`: wyłącznie warstwa HTTP.
- `backend/services/`: usługi współdzielone.
- `backend/web/`: sesja, CSRF, nagłówki i obsługa błędów.
- `backend/templates/` i `backend/static/`: widoki Jinja i PWA (pakowane w wheel).

Preferowany przepływ:

```text
route -> use case -> repository -> DB/cache
```

### Reguły

- Nie dodawaj nowego SQL do trasy, jeśli może trafić do repozytorium.
- Nie dodawaj logiki biznesowej do szablonu ani JS tylko po to, aby ominąć walidację
  w backendzie.
- Każda ważna walidacja istnieje po stronie serwera.
- Zmiana schematu oznacza migrację Alembic i test.
- `backend/alembic/baseline.sql` jest zamrożonym schematem rewizji 0001; nie dodawaj
  do niego przyszłych pól. Aktualizuj migrację i zrzut `schema.sql` razem.
  Testy bazy danych sprawdzają pustą bazę, aktualizację z historią oraz ponowny start.
- Dane historyczne są ważniejsze niż wygoda usuwania (DELETE).
- Mutacja offline musi być bezpieczna przy ponowieniu (idempotentna).
- Nie wykonuj dużego refaktoringu niezwiązanego z zadaniem.

## Test-first dla regresji

Jeżeli naprawiasz błąd:

1. odtwórz go testem,
2. potwierdź, że test nie przechodzi,
3. napraw błąd,
4. potwierdź, że test przechodzi i nie ma regresji.

Szczególnie dotyczy to:

- liczników,
- rozpoczęcia i zakończenia wyjazdu,
- przypisania sprzętu do pojazdu,
- miękkiego usuwania i wycofywania,
- logowania i administracji,
- ponowień offline,
- raportów.

## Commity

Stosuj Conventional Commits:

- `feat:`
- `fix:`
- `refactor:`
- `test:`
- `docs:`
- `chore:`

Preferuj małe, logiczne commity.

Nie mieszaj automatycznego formatowania całego repozytorium ze zmianą funkcjonalną.

## Gałęzie

Dla większych zmian używaj gałęzi funkcyjnej (feature branch). Nie zakładaj na sztywno
jednej nazwy, np. `hermes-10-10-improvements`.

Przykłady:

- `feat/trip-lifecycle`
- `feat/offline-sync-v2`
- `fix/equipment-history`
- `feat/psp-report`

## Pull requesty

Opisz zmianę w [szablonie pull requesta](.github/PULL_REQUEST_TEMPLATE.md): co się
zmienia, dlaczego i jak to sprawdziłeś.

## Kryteria ukończenia zadania

- zachowanie zgodne z [PRODUCT_SCOPE.md](PRODUCT_SCOPE.md),
- testy,
- Ruff bez błędów,
- Pyright bez błędów,
- migracja, jeśli jest potrzebna,
- brak regresji w historii danych,
- aktualizacja dokumentacji, jeśli zmienił się kontrakt produktu lub API.
