# Wdrożenie pilotażowe OSP Logbook

Najpierw przygotuj staging z fikcyjnymi danymi. Każda jednostka powinna mieć
osobną instancję, bazę i konto PostgreSQL, Redis, domenę i sekrety. Aplikacja nie
zapewnia izolacji wielu OSP w jednej instancji.

## Spis treści

- [Konfiguracja i uruchomienie](#konfiguracja-i-uruchomienie)
- [Kopia, odtworzenie i powrót po awarii](#kopia-odtworzenie-i-powrót-po-awarii)
- [Pierwsza jednostka](#pierwsza-jednostka)

## Konfiguracja i uruchomienie

1. Przygotuj PostgreSQL 17, Redis 7 i rejestrację błędów. Nie udostępniaj portów
   bazy, Redis ani Gunicorna w internecie. Skonfiguruj chroniony plik zmiennych
   środowiskowych na podstawie [`.env.example`](../.env.example), poza repozytorium.
2. Ustaw `FLASK_ENV=production`, `SECRET_KEY` (losowy, min. 32 znaki),
   `DATABASE_URL` z TLS (najlepiej `sslmode=verify-full` z zaufanym CA),
   `RATELIMIT_STORAGE_URI` oraz `REDIS_URL` prywatnej usługi Redis. Dla pustej
   bazy ustaw też losowe `BOOTSTRAP_ADMIN_PASSWORD` (min. 16 znaków) i opcjonalnie
   `BOOTSTRAP_ADMIN_USERNAME`.
3. Skonfiguruj HTTPS. Przykład w [`etc/nginx/`](../etc/nginx/sites-available/osp-logbook.conf)
   nasłuchuje na HTTP: nie publikuj go bez TLS. Dodaj certyfikat i przekierowanie
   HTTP na HTTPS albo ustaw zaufany terminator TLS i odpowiednio dopasuj
   przekazywane nagłówki. `OSP_TRUST_PROXY=1` ustaw tylko wtedy, gdy aplikacja
   jest osiągalna wyłącznie przez zaufane proxy (ostatnie w łańcuchu), które
   nadpisuje `X-Forwarded-For` i `X-Forwarded-Proto` wiarygodnymi wartościami.
   W produkcji całe żądanie jest ograniczone do 2 MiB (`MAX_CONTENT_LENGTH` oraz
   `client_max_body_size 2M` w nginx). Limit pliku CSV przy imporcie to 2 MiB
   minus 16 KiB rezerwy na narzut multipart (2 080 768 bajtów), a nie pełne
   2 MiB; strona importu i API pokazują ten sam limit. Przykładowa konfiguracja
   nginx zwraca dla `/api/` ten sam JSON `payload_too_large` co Flask (blok
   `location /api/` z `error_page 413 = @json413`); przy własnej konfiguracji
   nginx dodaj taki blok albo licz się z odpowiedzią HTML 413 przed Flaskiem.
   Limit rozmiaru jest sprawdzany przy każdym żądaniu (przeglądarka, nginx,
   Flask), także przy ponowieniu z tym samym kluczem importu i jeszcze przed
   odczytem pokwitowania. Obniżenie limitu może więc odmówić powtórki już
   zatwierdzonego pliku (bez duplikowania wpisów). Przed obniżeniem limitu
   odczekaj 7 dni okna ponowień albo uzgodnij importy.
4. Zbuduj obraz: `docker build -t osp-logbook:pilot .`. Uruchom go z ustawieniami
   z punktu 2 we właściwej prywatnej sieci. Alternatywa:
   `gunicorn --config gunicorn.conf.py wsgi:app` (starsze `app:app` nadal działa). [`etc/systemd/`](../etc/systemd/system/osp-logbook.service)
   zawiera szablon z gniazdem Unix do dopasowania do hosta. W jednostce systemd
   dyrektywa `MemoryDenyWriteExecute=yes` jest zakomentowana: blokuje pamięć
   jednocześnie zapisywalną i wykonywalną, której mogą potrzebować closure
   libffi (Python `ctypes`/`cffi`). Włącz ją dopiero po sprawdzeniu, że usługa
   startuje i obsługuje żądania na docelowym hoście. [`render.yaml`](../render.yaml)
   nie jest zweryfikowaną instrukcją hostingu produkcyjnego.
5. Aplikacja wykonuje `alembic upgrade head` podczas startu. Przed aktualizacją
   zrób kopię, zweryfikuj odtwarzanie i przećwicz aktualizację na odtworzonej
   kopii testowej. Nie uruchamiaj różnych wersji aplikacji przy jednej bazie
   równocześnie. Sprawdź `/health` po HTTPS, a osobno próbne logowanie, Redis
   i raport. `/health` sprawdza bazę, nie zastępuje tych prób.
6. Sprawdź logowanie administratora, włącz MFA i usuń `BOOTSTRAP_ADMIN_PASSWORD`
   z konfiguracji po utworzeniu konta. Potwierdź ponowny start bez tego hasła.
   Każda osoba powinna mieć własne konto.

## Kopia, odtworzenie i powrót po awarii

Ustaw chroniony `OSP_BACKUP_DIR` i zapewnij `DATABASE_URL` dla zadania kopii.
Wymagane są Bash, `pg_dump`, `psql`, `gzip` i `sha256sum`; użyj klienta
PostgreSQL zgodnego z wersją serwera. Polecenia na hoście administracyjnym:

```bash
bash scripts/osp-backup.sh
# OSP_RESTORE_DATABASE_URL wskazuje osobną, pustą bazę testową:
bash scripts/osp-restore.sh /sciezka/do/db-YYYYMMDD-HHMMSS-identyfikator.sql.gz
```

Skrypty: [`scripts/osp-backup.sh`](../scripts/osp-backup.sh) i
[`scripts/osp-restore.sh`](../scripts/osp-restore.sh).

Zaplanuj automatyczne kopie, alerty i wysyłkę szyfrowanych kopii poza host.
Przechowuj `.sha256` razem z archiwum. Suma wykrywa uszkodzenia, ale nie
uwierzytelnia pliku ani go nie szyfruje. Odtwarzaj tylko z zaufanego źródła.
Nie przekazuj DSN z hasłem w argumentach poleceń wpisywanych do historii powłoki.

Przed powrotem do wersji, która nie rozpoznaje kluczy importu (paragonów w
dzienniku zdarzeń), wstrzymaj importy CSV: poproś o zamknięcie stron importu,
zablokuj klientów API i uzgodnij niepewne importy (sprawdź listę tankowań i logi),
zanim pozwolisz na ponowienia. Starsza trasa ignoruje `import_key` i doda wpisy
drugi raz. Aplikacja nie może tego wymusić (po wycofaniu stary kod nie sprawdza
paragonów), więc ponowienia muszą pozostać zablokowane do końca uzgadniania.

Po odtworzeniu bazy z kopii starszej niż wykonane importy przeglądarka może nadal
pamiętać zapis „zaimportowano” dla pliku, którego wierszy i pokwitowania w
odtworzonej bazie nie ma. Ostrzeżenie o ponownym imporcie opiera się wtedy na
nieaktualnym zapisie: sprawdź listę tankowań w odtworzonej bazie i, jeśli partii
brakuje, potwierdź ponowny import albo wyczyść dane witryny w przeglądarce.

Po odtworzeniu uruchom izolowaną aplikację i sprawdź logowanie, liczbę rekordów,
tabelę migracji i próbkę raportów. Zmierz czas odtworzenia. Nie cofaj samego
obrazu po migracji bez sprawdzenia zgodności schematu. Jeśli potrzebujesz starszej
kopii, odtwórz ją do osobnej bazy i uzgodnij, jak uzupełnić nowsze wpisy.

## Pierwsza jednostka

Przejdź [listę odbiorową pilotażu](AUDYT_PILOTAZOWY.md). Przez ustalony okres
prowadź obie ewidencje i uzgadniaj rozbieżności. Po utracie telefonu, usunięciu
pamięci przeglądarki lub braku potwierdzenia synchronizacji użyj ewidencji
awaryjnej i sprawdź, czy rekord jest już na serwerze, zanim wprowadzisz go ponownie.
