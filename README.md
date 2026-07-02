# OSP Logbook

Wdrożenie w produkcji jest zgodne z Dockerfile i [render.yaml](render.yaml).

## Wymagania

- Python >= 3.12 (dev)
- PostgreSQL
- Redis (dla Flask-Limiter w produkcji)

## Konfiguracja

Przykładowe zmienne środowiskowe są w [.env.example](.env.example). Minimalny zestaw:

- `SECRET_KEY` — wymagany
- `DATABASE_URL` — wymagany
- `FLASK_ENV` — `development` | `production`
- `RATELIMIT_STORAGE_URI` — Redis w produkcji

## Uruchomienie (dev)

```bash
pip install -r requirements.txt -r requirements-dev.txt
python run.py
```

## Uruchomienie (prod)

```bash
gunicorn app:app
```

## Testy

```bash
pip install -r requirements-dev.txt  # jeśli nie zainstalowano wcześniej
pytest tests/ --no-header -q
```

## Konto administratora

Przy każdym logowaniu użytkownika o nazwie `admin`, system automatycznie
przywraca mu flagę `is_admin = TRUE`, jeśli została przypadkowo zmieniona
(np. ręczną edycją bazy). Operacja jest rejestrowana w dzienniku audytu.
Jest to zabezpieczenie konta bootstrapowego — nie należy na nim polegać
jako mechanizmie nadawania uprawnień innym użytkownikom.

## Migracje bazy

Alembic + startowe `schema.sql`. Więcej w `alembic.ini` i `backend/db.py`.
