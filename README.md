<div align="center">

# OSP Logbook

**Mobilna elektroniczna książka ewidencji pojazdów i sprzętu OSP, z obsługą pracy offline.**

[![CI](https://github.com/t91a60/osp-logbook/actions/workflows/ci.yml/badge.svg)](https://github.com/t91a60/osp-logbook/actions/workflows/ci.yml)
[![Python](https://img.shields.io/badge/python-%3E%3D3.12-3776AB?logo=python&logoColor=white)](pyproject.toml)
[![Licencja: MIT](https://img.shields.io/badge/licencja-MIT-blue)](LICENSE)

</div>

OSP Logbook to aplikacja mobile-first do prowadzenia ewidencji pojazdów i sprzętu
Ochotniczej Straży Pożarnej (OSP). Upraszcza rejestrowanie wyjazdów, stanów licznika,
kierowców, użycia sprzętu, tankowań i serwisu oraz przygotowywanie raportów.

## Spis treści

- [Status projektu](#status-projektu)
- [Funkcje](#funkcje)
- [Dokumentacja](#dokumentacja)
- [Stack technologiczny](#stack-technologiczny)
- [Wymagania](#wymagania)
- [Uruchomienie lokalne](#uruchomienie-lokalne)
- [Konfiguracja](#konfiguracja)
- [Testy i kontrola jakości](#testy-i-kontrola-jakości)
- [Inicjalizacja i aktualizacja bazy danych](#inicjalizacja-i-aktualizacja-bazy-danych)
- [Architektura](#architektura)
- [API](#api)
- [Model wdrożeń dla kolejnych jednostek](#model-wdrożeń-dla-kolejnych-jednostek)
- [Współtworzenie](#współtworzenie)
- [Licencja](#licencja)

## Status projektu

> [!WARNING]
> Projekt jest w fazie przygotowania do pilotażu produkcyjnego. Nie traktuj tej wersji
> jako gotowej do zastąpienia dotychczasowej ewidencji.

Cykl `ACTIVE → COMPLETED` aktualizuje jeden rekord wyjazdu. Jeżeli formularz wyjazdu
został wcześniej otwarty, aplikacja może zapisać operację lokalnie i wysłać ją po
odzyskaniu połączenia. Tankowania i serwis wymagają połączenia. Prywatnych stron nie da
się otworzyć od zera bez sieci. Szczegóły: [audyt pilotażowy](docs/AUDYT_PILOTAZOWY.md),
[instrukcja wdrożenia](docs/DEPLOYMENT.md) i [status](docs/STATUS.md).

## Funkcje

- **Wyjazdy**: rozpoczęcie i zakończenie wyjazdu jako jeden rekord (`ACTIVE → COMPLETED`),
  z licznikiem startowym i końcowym oraz wyliczanym przebiegiem.
- **Sprzęt**: sprzęt przypisany do pojazdu, ilość i czas pracy przy wyjeździe; wycofanie
  sprzętu nie usuwa historii.
- **Tankowania i serwis**: rejestr tankowań oraz wpisów serwisowych pojazdu.
- **Raporty**: raport dla okresu i pojazdu oraz widok do wydruku
  (`/report/print/<vehicle_id>/<period>`).
- **Korekty**: poprawki danych z zapisem, kto, kiedy i co zmienił.
- **Offline**: kolejka niewysłanych wyjazdów w przeglądarce, ponawiana po odzyskaniu
  połączenia (dotyczy wyjazdów, nie tankowań i serwisu).
- **Bezpieczeństwo**: logowanie z MFA (TOTP), ochrona CSRF, limit prób logowania,
  dziennik audytu.

Pełny zakres produktu opisuje [PRODUCT_SCOPE.md](PRODUCT_SCOPE.md).

## Dokumentacja

| Dokument | Zawartość |
| --- | --- |
| [PRODUCT_SCOPE.md](PRODUCT_SCOPE.md) | Zakres produktu i kryteria pilotażu |
| [DESIGN.md](DESIGN.md) | Kierunek wizualny interfejsu (po angielsku) |
| [docs/STATUS.md](docs/STATUS.md) | Aktualny status projektu |
| [docs/AUDYT_PILOTAZOWY.md](docs/AUDYT_PILOTAZOWY.md) | Ustalenia audytu i lista odbiorowa pilotażu |
| [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md) | Wdrożenie, kopie zapasowe i odtwarzanie |
| [SECURITY.md](SECURITY.md) | Zabezpieczenia i zgłaszanie usterek bezpieczeństwa |
| [CONTRIBUTING.md](CONTRIBUTING.md) | Zasady pracy nad kodem |

Dla osób rozwijających projekt zalecana kolejność czytania: [zakres produktu](PRODUCT_SCOPE.md),
[audyt pilotażowy](docs/AUDYT_PILOTAZOWY.md), [bezpieczeństwo](SECURITY.md)
i [współtworzenie](CONTRIBUTING.md).

## Stack technologiczny

- Python >= 3.12
- Flask, Jinja2 i vanilla JavaScript
- PWA z service workerem
- PostgreSQL 17 (psycopg2) i migracje Alembic
- Redis 7
- Flask-Limiter
- PyOTP (TOTP MFA)
- Docker i Gunicorn
- GitHub Actions
- pytest, Ruff i Pyright

## Wymagania

- Python 3.12 lub nowszy
- PostgreSQL 17 (lokalnie albo w kontenerze)
- Redis 7 (wymagany w trybie produkcyjnym dla limitowania żądań)
- Node.js, tylko do testów JavaScript (`node --test`)
- Docker, opcjonalnie: do testów integracyjnych bez własnych usług oraz do budowy obrazu

## Uruchomienie lokalne

Linux / macOS:

```bash
git clone https://github.com/t91a60/osp-logbook.git
cd osp-logbook
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt -r requirements-dev.txt
cp .env.example .env
# Uzupełnij w .env co najmniej SECRET_KEY i DATABASE_URL.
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
# Uzupełnij w .env co najmniej SECRET_KEY i DATABASE_URL.
Get-Content .env | Where-Object { $_ -match '^[A-Z_]+=' } | ForEach-Object {
  $key, $value = $_ -split '=', 2
  Set-Item -Path "Env:$key" -Value $value
}
python run.py
```

Następnie otwórz w przeglądarce:

```text
http://localhost:5000
```

Domyślnie `run.py` nasłuchuje na `127.0.0.1` i porcie `5000` (zmienne `OSP_DEV_HOST`
i `PORT`). W trybie produkcyjnym `run.py` odmawia startu; użyj wtedy Gunicorna
(`gunicorn --config gunicorn.conf.py wsgi:app`; starsze `app:app` nadal działa).

## Konfiguracja

Wszystkie zmienne są opisane w [`.env.example`](.env.example).

| Zmienna | Wymagana | Opis |
| --- | --- | --- |
| `SECRET_KEY` | tak | Klucz sesji. W produkcji losowy, co najmniej 32 znaki. |
| `DATABASE_URL` | tak | DSN PostgreSQL. Lokalnie `.env.example` używa `sslmode=disable`. |
| `BOOTSTRAP_ADMIN_PASSWORD` | tylko przy pierwszym uruchomieniu | Hasło pierwszego administratora. W produkcji co najmniej 16 znaków. |
| `BOOTSTRAP_ADMIN_USERNAME` | nie | Login pierwszego administratora (domyślnie `admin`). |
| `RATELIMIT_STORAGE_URI` | w produkcji | Magazyn limitów żądań; w produkcji musi wskazywać Redis. |
| `REDIS_URL` | nie | Adres Redis. |
| `FLASK_ENV` / `APP_ENV` | nie | Wartość `production` włącza tryb produkcyjny. |
| `OSP_TRUST_PROXY` | nie | `1` tylko wtedy, gdy aplikacja jest dostępna wyłącznie przez zaufane proxy. |

W produkcji wymagane są dodatkowo: limitowanie żądań oparte na Redis, losowy
`SECRET_KEY` o długości co najmniej 32 znaków oraz, jeśli podano,
`BOOTSTRAP_ADMIN_PASSWORD` o długości co najmniej 16 znaków. Przed udostępnieniem
aplikacji skonfiguruj HTTPS na zaufanym proxy. Szczegóły:
[instrukcja wdrożenia](docs/DEPLOYMENT.md).

## Testy i kontrola jakości

```bash
ruff check backend tests app.py run.py wsgi.py
ruff format --check backend tests app.py run.py wsgi.py
pyright
pytest tests/ -q
node --test tests/js/*.test.cjs
```

Testy integracyjne domyślnie korzystają z Dockera albo z istniejących, jednorazowych
usług wskazanych przez `OSP_TEST_POSTGRES_DSN` i `OSP_TEST_REDIS_URL`. **Nigdy nie
kieruj tych zmiennych na działającą bazę produkcyjną ani stagingową:** testy
integracyjne tworzą, zmieniają i usuwają dane. Test odtwarzania kopii wymaga też
`pg_dump` i `psql`.

Bez Dockera uruchom `pytest tests/ --ignore=tests/integration -q`. Próg pokrycia 85%
jest egzekwowany w CI na pełnym zestawie testów (razem z integracyjnymi), więc przebieg
bez testów integracyjnych może pokazać niższy wynik. CI dodatkowo uruchamia
`pip-audit` i buduje obraz Docker.

## Inicjalizacja i aktualizacja bazy danych

Przy starcie aplikacja wykonuje `alembic upgrade head`, a potem inicjalizuje konto
administratora. Pusta baza powstaje z zamrożonego `backend/alembic/baseline.sql`
(rewizja 0001), a następnie przechodzi przez wszystkie kolejne migracje.
`schema.sql` to aktualny zrzut schematu, a nie baza migracji. Istniejące bazy utworzone
z tego zrzutu mogą przejść ten sam łańcuch aktualizacji bez oznaczania ani pomijania
rewizji. Ponowny start nie tworzy rekordów od nowa i nie resetuje hasła istniejącego
administratora.

Źródłem prawdy o wersji migracji jest `alembic_version`. Starsza tabela
`schema_version` zostaje dla zgodności i diagnostyki. W produkcji start zostaje
przerwany, jeśli nie powiedzie się migracja albo wymagana inicjalizacja administratora.

Pula połączeń domyślnie wymaga TLS i uwzględnia jawny `sslmode` w `DATABASE_URL`,
w tym `verify-full`. Jednorazowe lokalne bazy integracyjne używają `sslmode=disable`;
we wdrożeniu używaj DSN z TLS.

## Architektura

```text
Przeglądarka / PWA
    |
Trasy Flask
    |
Use case'y aplikacji
    |
Repozytoria / usługi
    |
PostgreSQL + Redis
```

| Katalog / plik | Zawartość |
| --- | --- |
| `app.py` | Fabryka aplikacji Flask, `/health`, rejestracja tras |
| `run.py` | Serwer deweloperski |
| `wsgi.py` | Punkt wejścia Gunicorna (`wsgi:app`) |
| `backend/domain/` | Wyjątki i reguły domenowe |
| `backend/application/` | Use case'y biznesowe |
| `backend/infrastructure/` | Repozytoria i cache |
| `backend/routes/` | Warstwa HTTP Flask |
| `backend/services/` | Usługi audytu i cache |
| `backend/web/` | Sesja, CSRF, CSP, obsługa błędów |
| `backend/templates/` | Widoki Jinja |
| `backend/static/` | JS, CSS, PWA, service worker |
| `backend/alembic/` | Migracje bazy danych |
| `scripts/` | Kopia zapasowa, odtwarzanie, kontrola stanu |
| `etc/` | Przykładowe konfiguracje nginx, systemd i cloudflared |
| `tests/` | Testy jednostkowe, integracyjne i JavaScript |

## API

Opis OpenAPI jest dostępny pod adresem:

```text
/api/openapi.json
```

Interfejs używa sesji w ciasteczku i ochrony CSRF. Zachowanie mutacji w API jest nadal
rozwijane w ramach prac nad wyjazdami i trybem offline. Zamiast zakładać, że starsza
semantyka endpointów się nie zmieni, sprawdź aktualny kod i opis OpenAPI.

## Model wdrożeń dla kolejnych jednostek

Dla przyszłych wdrożeń w innych jednostkach OSP preferowany model to:

- jedna baza kodu,
- konfigurowalny profil jednostki,
- osobna instancja aplikacji dla każdej OSP,
- osobna baza danych dla każdej OSP,
- osobne sekrety i kopie zapasowe dla każdej OSP.

Wspólna, wielodostępna baza SaaS jest na razie świadomie poza zakresem.

## Współtworzenie

Zasady pracy nad kodem, commity i kryteria ukończenia zadania opisuje
[CONTRIBUTING.md](CONTRIBUTING.md). Problemy bezpieczeństwa zgłaszaj zgodnie z
[SECURITY.md](SECURITY.md).

## Licencja

MIT, zobacz [LICENSE](LICENSE).
