# Checkpointy roadmapy

## 2026-10-06: świeża analiza

- Branch: `feat/trip-lifecycle`, HEAD: `6d59036`.
- Zachowano cztery zmodyfikowane pliki i sześć nieśledzonych plików, w tym
  częściową implementację P0.1, migrację `20261006_0006` i `DESIGN.md`.
- Architektura: Flask routes, application use cases, repositories/raw SQL,
  PostgreSQL, Redis, Jinja i vanilla JS/PWA.
- CI: Python 3.12, Ruff, Pyright, pytest z coverage >= 85%, Docker build;
  integracje uruchamiają osobne kontenery PostgreSQL 17 i Redis 7.
- Dostępne: Python 3.12.10, `.venv`, Ruff, Pyright, pytest, Node.
- Ruff: PASS. Pyright: 0 errors, 0 warnings.
- `pytest tests/ -q`: przerwany po 120 s; błędy inicjalizacji integracji.
- Testy poza integracjami: pierwsza próba przekroczyła 600 s. Po skierowaniu
  wszystkich połączeń procesu na testowy localhost i ograniczeniu timeoutu:
  534 PASS (469,74 s), coverage 82,61%; próg CI 85% FAIL.
- Integracja P0.1: ERROR przed SQL, DockerException, brak `docker_engine`.
- Docker CLI niedostępny. Katalog PostgreSQL 18 ma wyłącznie `data/`, bez `bin/`.
- Nie wykonano migracji ani Docker build. Nie ma dostępnego narzędzia LSP;
  analiza symboli poprzez wyszukiwanie i Pyright.

## P0.1: BLOCKED

- Zastany przepływ: AddTripUseCase -> TripRepository.add -> INSERT trips.
  Domyślnie COMPLETED, jawnie dostępny ACTIVE. Brak StartTrip/FinishTripUseCase.
- Minimalna akceptacja: dwa stany zapisane w DB, legacy jako COMPLETED bez
  zmiany pozostałych danych i relacji, inicjalizacja nowej bazy, wykonana
  migracja starej bazy.
- Testy jednostkowe istnieją i przechodzą w bazowym suite.
- Ryzyko kompatybilności: schema.sql zawiera już status, deleted_at i TOTP,
  a migracje 0004/0005/0006 dodają te kolumny bez sprawdzania ich istnienia.
  Baseline 0001 nie tworzy tabel; samo `alembic upgrade head` nie inicjalizuje
  pustej bazy. Nie poprawiano migracji bez możliwości wykonania regresji DB.
- Kryteria: NIE spełnione, brak dowodu z realnego PostgreSQL.
- Blokada: potrzebny działający Docker z kontenerami Linux do testcontainers.
- Następny krok: wykonać regresję inicjalizacji i pełnego upgrade na izolowanym
  PostgreSQL 17; dopiero potem domknąć P0.1 i rozpocząć P0.2.
- Niezależna praca: P4.1, autoryzacja administratora fail-closed.

## P4.1: DONE

- Minimalna zmiana: admin_required odrzuca błędy połączenia, tworzenia kursora,
  zapytania, odczytu i zamknięcia kursora. Nie ufa fladze sesji; wymaga
  świeżego boolean TRUE. Odmowa usuwa starą flagę, akcja nie jest wykonywana.
- RED: 6 FAIL, 5 PASS, w tym pięć awarii DB przepuszczających akcję z kodem 200.
- GREEN: pełny suite poza integracjami 545 PASS, 22,63 s (11 nowych regresji).
- Ruff PASS, Pyright 0 errors/warnings, `git diff --check` PASS.
- Coverage 83,17%: próg 85% nadal FAIL. Integracje i Docker build nadal BLOCKED
  przez brak Dockera. Nie oznaczono pełnego CI ani fazy P4 jako DONE.
- Fixture administracji potwierdza rolę przez osobny mock DB, zamiast polegać
  na dawnym fail-open. Inicjalizacja aplikacji w fixture nie uruchamia migracji
  ani bootstrapu przeciw zastanemu DATABASE_URL; testy db.py pozostają aktywne.
- Akceptacja podpunktu: TAK, regresje HTTP i dotychczasowe testy są zielone.
- Ryzyko: mutacje tankowania/serwisu/wyjazdu nadal przekazują flagę z sesji.
- Następny krok: P4.2, współdzielona świeża decyzja dla tych mutacji.

## P4.2: DONE

- Przepływ: HTTP -> is_current_user_admin (świeży SELECT users.is_admin) ->
  command z potwierdzoną rolą -> use case/repository z kontrolą właściciela.
- Wspólny helper zastępuje wszystkie session.get("is_admin") w backendzie.
  Dekorator admin_required również korzysta z niego. Sesja odzwierciedla
  wynik odczytu, ale nie stanowi źródła uprawnienia.
- CompleteMaintenanceUseCase sprawdza istniejący wpis i właściciela PRZED
  wywołaniem repository.complete. Wcześniej odmowa następowała już po commit.
- Minimalna akceptacja: cofnięta rola/błąd jej odczytu nie pozwala edytować,
  usuwać, kończyć ani powielać cudzych wpisów; właściciel i zweryfikowany admin
  zachowują dostęp; brak zapisu i audytu przy odmowie.
- RED: 24 FAIL, 7 PASS. Wykazano commit przy cudzych rekordach i kontrolę
  właściciela po mutacji. Regresje GET doprecyzowano mockiem render_template,
  aby test autoryzacji nie zależał od zastanego braku szablonów: 2 FAIL (200
  zamiast odmowy). Asercje wymagają nieuruchomienia renderowania przy odmowie.
- GREEN: 50 regresji autoryzacji PASS (0,93 s); cały suite poza integracjami
  584 PASS (23,37 s). Dodatkowo pełny suite z kontrolami CI:
  584 PASS, 27 ERROR, 3 warnings (28,89 s).
- Wszystkie 27 ERROR to inicjalizacja testcontainers bez docker_engine;
  żaden test integracyjny nie wykonał SQL. Coverage 84,52%, próg CI 85% FAIL.
- Ruff PASS, Pyright 0 errors/warnings, `git diff --check` PASS.
- Akceptacja funkcjonalna podpunktu: TAK. Pełny CI/faza P4: NIE, pozostają
  blokady środowiska i coverage. Próg coverage i testy integracyjne zachowane.
- Nie zmieniano schematu ani SQL mutacji, nie wykonano migracji/deployu/pushu.
- Następny krok: udostępnić Docker z kontenerami Linux, wrócić do P0.1,
  wykonać regresję upgrade starej i inicjalizacji nowej bazy. Potem P0.2.

## Otwarte zależności i backlog

- P0.1 jest DONE. P0.2-P0.5 i P1 można kontynuować na zweryfikowanym cyklu
  wyjazdu; każdy punkt nadal wymaga własnych regresji.
- P2/P3 wymagają rzeczywistych testów PostgreSQL historii i raportów.
- P3.5: finalny formularz PSP Tychy wymaga aktualnego wzoru od jednostki.
- P4.3: audyt korekty musi być atomowy ze zmianą. Obecny AuditService zapisuje
  w osobnej transakcji i tłumi błędy. Wymagane realne testy rollback/commit;
  Docker i PostgreSQL są dostępne, więc punkt można odblokować implementacją.
- P4.4: retencja wymaga ustalenia podstaw i okresów przechowywania przed
  wdrożeniem komercyjnym. Nie wprowadzono automatycznego kasowania historii.
- P4.5 wymaga ukończenia P0-P3; aktualny checkpoint nie jest security passem.
- P5: istnieją skrypty backup/health i konfiguracja systemd/nginx, lecz brak
  wykonanego izolowanego restore. Docker jest dostępny; restore nadal nie jest
  wykonany, więc nie oznaczać DONE.
- P6: pilot zależy od P0-P5 i rzeczywistych testów Safari iOS/Android Chrome.
- Potwierdzony backlog: routes fuel_edit i maintenance_edit wskazują na
  nieistniejące templates/fuel_edit.html i templates/maintenance_edit.html.
  Uprawniony GET kończy się TemplateNotFound/500; regresje autoryzacji nie
  stanowią testu gotowości tych formularzy.

## Komendy odtworzenia kontroli na Windows

Do uruchomień jednostkowych użyto jawnego, lokalnego testowego DATABASE_URL
na zamkniętym porcie, aby nie używać zastanej konfiguracji bazy:

```powershell
$env:DATABASE_URL='postgresql://test:test@127.0.0.1:1/osp_test?connect_timeout=1'
$env:PGCONNECT_TIMEOUT='1'
.\.venv\Scripts\ruff.exe check backend tests app.py run.py
.\.venv\Scripts\pyright.exe
.\.venv\Scripts\python.exe -m pytest tests/ --ignore=tests/integration -q --cov=backend --cov-report=term --cov-fail-under=85
.\.venv\Scripts\python.exe -m pytest tests/ --no-header -q --cov=backend --cov-report=term --cov-fail-under=85 --tb=short
```

Integracje zawsze tworzą własne kontenery przez testcontainers; powyższy URL
nie jest ich bazą docelową. Po włączeniu Dockera ponowić pełny suite i build.

## Ponowna weryfikacja środowiska: P0.1 nadal BLOCKED (historyczne, rozwiązane 2026-11-07)

- Kontynuacja na `feat/trip-lifecycle`, HEAD nadal `6d59036`.
  Zastane zmiany i nieśledzone pliki zachowane.
- `Get-Command docker -ErrorAction SilentlyContinue`: brak wyniku, CLI nie
  jest dostępne w PATH tego procesu.
- `Test-Path` dla standardowych ścieżek Docker Desktop i jego docker.exe
  w `C:\Program Files\Docker\Docker`: oba wyniki FALSE.
- Dodatkowy odczyt przez zainstalowany Docker SDK (`docker.from_env()`
  i `client.info()`): DockerException, brak potwierdzonego dostępu do demona.
  Nie można potwierdzić obsługi Linux containers.
- `git diff --check`: PASS, jedynie ostrzeżenia Git o konwersji LF/CRLF.
- Potrzebna czynność: zainstalować lub udostępnić Docker Desktop, uruchomić
  go w trybie Linux containers i dodać Docker CLI do PATH. Po zmianie PATH
  uruchomić nową sesję terminala/agenta. Warunek odblokowania:
  `docker version` pokazuje Client i Server, a `docker info --format '{{.OSType}}'`
  zwraca `linux`.
- Zgodnie z poleceniem zatrzymano pracę zależną od PostgreSQL. Nie dodawano
  ani nie naprawiano migracji bez możliwości wykonania regresji na realnej DB.
  Nie uruchamiano ponownie integracji, Ruff, Pyright ani pełnego pytest;
  poprzednie wyniki nie są nowym zaliczeniem kontroli.
- Akceptacja P0.1: nadal NIE. Status pozostaje BLOCKED, P0.2 nie rozpoczęto.
- Następny krok po odblokowaniu: regresja konfliktu schema.sql/Alembic przez
  rzeczywistą ścieżkę startu aplikacji, pustą i poprzednią bazę z rekordami
  oraz powtórne uruchomienie; minimalna naprawa i pełne wymagane kontrole.

## P0.1: DONE (2026-11-07)

- Kontrakt startu: `alembic upgrade head` tworzy pustą bazę z zamrożonego
  `alembic/baseline.sql` (rewizja 0001), a następnie wykonuje 0002-0006.
  Rewizje 0004-0006 używają `IF NOT EXISTS` i sprawdzenia ograniczenia, więc
  baza utworzona ze snapshotu `schema.sql` przechodzi ten sam łańcuch bez
  ponownego dodawania kolumn.
- `schema.sql` jest snapshotem aktualnego schematu, nie baseline'em migracji.
  `alembic_version` jest wiążącą wersją migracji; `schema_version` zostaje
  dla kompatybilności i diagnostyki. CI nie ignoruje już błędu `psql -f schema.sql`.
- `backend/db.py`: pula honoruje jawne `sslmode` z DSN (domyślnie nadal
  `require`); produkcja przerywa start przy błędzie migracji lub bootstrapu
  admina, development/testowanie loguje i kontynuuje. `alembic/env.py` nie
  wyłącza loggerów aplikacji (`disable_existing_loggers=False`).
- Nowe `tests/integration/test_database_startup.py` (7 testów) pokrywa:
  pustą bazę przez realny `create_app` i restart, bazę ze snapshotu
  `schema.sql`, upgrade z danymi legacy (w tym wersjonowany do 0005),
  odrzucenie niepoprawnych danych bez stampowania head oraz brak hasła
  bootstrap. Istniejący `test_trip_lifecycle.py` pokrywa statusy i historię.
- Dowód końcowy: `pytest tests/integration/` -> 33 PASS; pełny
  `pytest tests/ --cov=backend --cov-fail-under=85` -> 632 PASS,
  89,09% coverage; Ruff PASS; Pyright 0 errors/warnings; `git diff --check`
  PASS (tylko ostrzeżenia Git o LF/CRLF).
- Środowisko: Docker Desktop 4.98.0 zainstalowany przez winget; serwer
  29.9.2, `OSType=linux`; obrazy testcontainers pobrane przez SDK.
- Acceptance criteria: TAK. Następny punkt: P0.2 StartTripUseCase.
- Nowe ryzyko/backlog: helper `docker-credential-desktop` nie jest w PATH
  procesu testowego; build przez SDK wymaga dodania
  `C:\Program Files\Docker\Docker\resources\bin` do PATH. Nie zmieniano
  globalnej konfiguracji poświadczeń.

## P0.2: DONE (2026-11-07)

- `StartTripUseCase` + `StartTripCommand` w `backend/application/trips.py`
  tworzą jeden rekord ACTIVE. Wymagane: pojazd, kierowca, data, godzina
  rozpoczęcia, odo_start, cel i actor. `odo_end` pozostaje NULL do P0.3.
- Walidacja: aktywny pojazd, odo_start > 0, odo_start >= ostatni znany
  licznik (`VehicleRepository.get_last_km`), poprawna data i HH:MM, brak
  drugiego aktywnego wyjazdu. `IntegrityError` z bazy jest mapowany na
  `ValidationError`, więc wyścig startów nie tworzy duplikatu.
- `TripRepository.get_active_by_vehicle()` odczytuje aktywny wyjazd bez
  soft-deleted rekordów; protokół repozytorium został rozszerzony.
- Migracja `20261007_0007` dodaje częściowy unikalny indeks
  `uq_trips_active_vehicle ON trips (vehicle_id) WHERE status = 'ACTIVE'
  AND deleted_at IS NULL`; ten sam indeks jest w snapshocie `schema.sql`,
  a `schema_version` podniesiono do 14.
- Fabryka: `UseCaseFactory.get_start_trip_use_case()`; eksporty
  `StartTripCommand`/`StartTripUseCase` w `backend/application`.
- Regresje: `tests/test_start_trip.py` (sukces, normalizacja godziny,
  licznik równy ostatniemu, brak historii, wymagane pola, zły pojazd,
  drugi aktywny wyjazd, IntegrityError, zła data/godzina),
  `tests/test_trip_repository.py` (odczyt aktywnego wyjazdu) oraz
  `tests/integration/test_trip_lifecycle.py` (częściowy indeks pozwala
  tylko na jeden ACTIVE, dopuszcza kolejny po COMPLETED lub soft-delete).
- Dowód końcowy: `pytest tests/integration/` -> 34 PASS; pełny
  `pytest tests/ --cov=backend --cov-fail-under=85` -> 658 PASS,
  89,31% coverage; Ruff PASS; Pyright 0 errors/warnings; Docker build PASS
  (`osp-logbook:checkpoint-p0-2`, `sha256:741cfb4eab34`).
- Acceptance criteria: TAK. Następny punkt: P0.3 FinishTripUseCase.
- Backlog: route/UI nadal korzysta z `AddTripUseCase`; podłączenie startu
  do Quick Trip/frontendu należy do P0.4/P0.5. Szerokie mapowanie każdego
  `IntegrityError` na komunikat o aktywnym wyjeździe warto zawęzić, gdy
  start zacznie zapisywać sprzęt.

## P0.3-P0.5: DONE (2026-11-08)

- P0.3: `FinishTripUseCase` + `FinishTripCommand` aktualizują ten sam rekord
  ACTIVE do COMPLETED (`odo_end`, `time_end`). Walidacja: trip ACTIVE,
  `odo_end >= odo_start`, poprawna godzina, idempotentne i race-safe
  zakończenie. `TripRepository.finish()` używa warunkowego UPDATE i
  unieważnia cache dashboard/last_km/report.
- P0.4: `/api/trips` używa `StartTripUseCase`; pole `quickOdoStart` jest
  wymagane; brak licznika odrzuca operację przed zapisem.
- P0.5: `/api/trips/active` zwraca aktywny wyjazd z backendu;
  `ActiveTrip.syncFromServer()` synchronizuje localStorage z backendem.
- Testy: `tests/test_finish_trip.py`, `tests/test_trip_repository.py`,
  `tests/integration/test_trip_lifecycle.py`; istniejące testy API
  zaktualizowane do `StartTripUseCase`.
- Dowód: pełny `pytest tests/` -> 689 PASS, 88,79% coverage; Ruff PASS;
  Pyright 0 errors/warnings.
- Acceptance criteria P0: TAK. Następny punkt: P1 (jeden bezpieczny system offline).

## Sprint porzadkujacy + P4/P5/P6 (2026-11-10)

- Legacy offline queue zmigrowana do OfflineQueue; usunieto _saveToOfflineQueue.
- report_print zmigrowany na ReportRepository.
- EquipmentRepository + protokol + testy.
- P4: korekty atomowe, retencja, security checklist.
- P5: backup/restore scripts + docs/DEPLOYMENT.md.
- P6: dostepnosc klawiatury i status sync.
- Bramki: Ruff PASS, Pyright 0, pytest 703 PASS, 86.67% coverage.
