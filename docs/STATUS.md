# Stan projektu

Ocena: 2026-10-23. **Alpha przed pilotażem**, na podstawie przeglądu kodu, nie potwierdzonej eksploatacji.

## Co istnieje w implementacji

- `backend/application/trips.py`: dodawanie i odczyt wyjazdów przez use case oraz repozytoria.
- `backend/routes/`: obsługa wyjazdów, tankowań, serwisu, administracji i API; `templates/` i `static/`: interfejs Jinja/JavaScript/PWA.
- PostgreSQL, Redis, migracje Alembic i testy są częścią repozytorium. Nie jest to już aplikacja oparta wyłącznie na SQLite, mimo starszego opisu repo na GitHubie.

## W toku, nie jako ukończone funkcje

- Lokalna gałąź `feat/trip-lifecycle` ma niezatwierdzone zmiany schematu, repozytoriów, autoryzacji i testów. `backend/domain/trips.py` definiuje ACTIVE/COMPLETED, ale samo enum nie dowodzi ukończenia flow start/powrót.
- `HERMES_PLAN.md` oznacza P0.1-P0.5 jako DONE (2026-11-08). Cykl start → powrót aktualizuje ten sam rekord, Quick Trip wymaga licznika startowego, a aktywny wyjazd jest synchronizowany z backendem. Następny etap: P1 (jeden bezpieczny system offline).
- Nadal występują IndexedDB (`static/app.js`, `static/sw.js`) i osobna kolejka localStorage `osp_quick_queue_v2` (`static/js/osp-quicktrip.js`). Nie potwierdzono jednego idempotentnego mechanizmu offline.

## Warunki dalszej oceny

- Start i finish muszą aktualizować ten sam rekord, z walidacją liczników i testem integracyjnym. Nie oznaczono tego jako Done.
- Wymagają weryfikacji: retry i duplikaty offline, zachowanie historii sprzętu, kompletność raportów, backup/restore i działanie na urządzeniu.
- Aktualną roadmapą pozostaje `HERMES_PLAN.md`, a zakresem domenowym `PRODUCT_SCOPE.md`. Oba pliki są dokumentacją produktu, nie plikami do automatycznego usuwania.

## Weryfikacja tego audytu

- Nie uruchomiono pytest, Ruff, Pyright, migracji, Docker build ani aplikacji. Trwająca lokalna praca dotyczy bazy i autoryzacji; audyt dokumentacji nie uruchamia usług ani migracji na istniejących danych.
- Ostatnie sprawdzone zdalne CI na commicie `6d59036` było zielone. Nie obejmuje niezatwierdzonych lokalnych zmian i nie dowodzi gotowości pilotażu.
- Nie potwierdzono działającego publicznego demo ani rzeczywistego wdrożenia w jednostce. Wzmianka o OSP Międzyrzecze opisuje deklarowany kontekst, nie zweryfikowane użycie produkcyjne.
- README i roadmapa miały zmiany użytkownika przed audytem i nie zostały nadpisane. Instrukcje startu w README uruchamiają inicjalizację/migracje bazy; używaj wyłącznie przygotowanego środowiska developerskiego.
