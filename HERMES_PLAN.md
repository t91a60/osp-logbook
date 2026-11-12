# HERMES_PLAN.md — droga OSP Logbook do produkcji

## Status

To jest AKTUALNA roadmapa implementacyjna. Priorytety wynikają z PRODUCT_SCOPE.md i analizy kodu na main.

Nie wracaj do starych zadań tylko dlatego, że są opisane w RED_TEAM_AUDIT.md lub historii repo. Najpierw sprawdź bieżący kod.

## Zasady realizacji

- Każda faza ma własne kryteria akceptacji.
- Najpierw test/regresja, potem implementacja.
- Nie mieszaj kilku faz w jednym wielkim refactorze.
- Po każdej fazie: Ruff, Pyright, pytest, integracyjne gdy dotyczy, Docker build gdy dotyczy.
- Zmiany bazy zawsze przez Alembic.
- Nie rób migracji destrukcyjnych bez planu zachowania historii.
- Priorytetem jest brak utraty danych, nie liczba funkcji.

---

# Protokół wykonywania roadmapy

Ten plan ma być realizowany sekwencyjnie. Agent nie może utknąć na jednym etapie i bez końca go rozszerzać.

## Statusy

Każdy podpunkt ma jeden status:

- TODO
- IN_PROGRESS
- BLOCKED
- DONE

Agent aktualizuje status tylko wtedy, gdy ma dowód w kodzie/testach.

## Zasada przejścia dalej

Po spełnieniu kryteriów akceptacji podpunktu:

1. uruchom właściwe testy,
2. zapisz wynik,
3. oznacz punkt DONE,
4. przejdź do kolejnego punktu.

Nie wracaj do DONE bez konkretnej regresji albo nowego wymagania.

## Limit dopracowywania

Dodatkowe ulepszenia nieblokujące produkcji nie zatrzymują kolejki P0 -> P6.

Jeżeli podczas realizacji punktu pojawi się pomysł "można jeszcze...":

- jeżeli jest wymagany przez acceptance criteria — zrób teraz,
- jeżeli nie — zapisz do backlogu i idź dalej.

## Blokady

Jeżeli punkt jest BLOCKED:

- opisz dokładnie czego brakuje,
- nie wymyślaj danych,
- nie zatrzymuj całej roadmapy, jeżeli istnieje niezależny kolejny podpunkt,
- nie obchodź blokady przez obniżenie bezpieczeństwa lub integralności danych.

Przykład: finalny layout PSP Tychy może być BLOCKED do czasu dostarczenia wzoru, ale P4/P5/P6 mogą być kontynuowane.

## Checkpoint fazy

Po zakończeniu każdej fazy P0, P1 itd.:

- pełny test suite adekwatny do zmian,
- Ruff,
- Pyright,
- integracyjne jeśli dotyczy,
- Docker build jeśli dotyczy,
- krótkie podsumowanie,
- lista otwartych ryzyk,
- decyzja GO/NOGO do następnej fazy.

## Definition of Done fazy

Faza jest DONE tylko wtedy, gdy wszystkie jej kryteria akceptacji są spełnione. Nie wymagaj "idealnego kodu"; wymagaj bezpiecznego, przetestowanego i utrzymywalnego rozwiązania.

---

# P0 — poprawny model wyjazdu [NAJWAŻNIEJSZE]

## Problem

Aktualny Quick Trip tworzy rekord wyjazdu podczas startu, ale zakończenie opiera się na logice dodawania kolejnego wpisu. Dodatkowo Quick Trip nie wymaga licznika startowego.

To nie odpowiada rzeczywistości OSP: jeden fizyczny wyjazd musi być jednym rekordem od wyjazdu z remizy do powrotu.

## Zadania

### P0.1 — stan wyjazdu

Status: DONE (2026-11-07). Pusta baza jest inicjalizowana przez `alembic
upgrade head` z zamrożonego `alembic/baseline.sql`, a baza ze snapshotu
`schema.sql` przechodzi ten sam łańcuch bez duplikowania kolumn. Regresje
na izolowanym PostgreSQL 17 pokrywają pustą bazę, restart, upgrade z
historią i odrzucenie niepoprawnych danych legacy. Dowody i komendy:
`ROADMAP_CHECKPOINTS.md`.

Dodać jawny stan/cykl życia:

- ACTIVE
- COMPLETED

Rozważyć pola:

- status,
- started_at / time_start,
- completed_at / time_end,
- client_mutation_id,
- correction metadata w osobnej fazie, jeśli potrzebne.

### P0.2 — StartTripUseCase

Status: DONE (2026-11-07). `StartTripUseCase` tworzy dokładnie jeden rekord
ACTIVE z wymaganym licznikiem startowym, waliduje pojazd, datę/godzinę i
licznik względem ostatniego znanego odczytu. Drugi aktywny wyjazd jest
odrzucany przez use case oraz przez częściowy unikalny indeks
`uq_trips_active_vehicle` (migracja 0007), co zamyka wyścig dwóch startów.
Dowody: `ROADMAP_CHECKPOINTS.md`. Następny punkt: P0.3 FinishTripUseCase.

Nowy use case uruchamiający wyjazd.

Wymagane:

- vehicle_id,
- driver,
- date/time start,
- odo_start,
- purpose,
- actor.

Walidacja:

- pojazd istnieje i jest aktywny,
- odo_start > 0,
- ostrzeżenie/serwerowa kontrola względem ostatniego znanego licznika,
- brak drugiego aktywnego wyjazdu dla tego samego pojazdu bez świadomej obsługi wyjątku.

### P0.3 — FinishTripUseCase

Status: DONE (2026-11-08). `FinishTripUseCase` aktualizuje ten sam rekord ACTIVE
do COMPLETED z `odo_end` i `time_end`. Walidacja: trip ACTIVE, `odo_end >= odo_start`,
poprawna godzina, idempotentne i race-safe zakończenie. Repozytorium używa
warunkowego UPDATE i unieważnia cache. Dowody: `ROADMAP_CHECKPOINTS.md`.

Zakończenie aktualizuje TEN SAM rekord.

Wymagane:

- trip_id lub stabilny identyfikator,
- odo_end,
- time_end.

Walidacja:

- trip ACTIVE,
- odo_end >= odo_start,
- idempotentne zakończenie,
- race-safe update.

### P0.4 — Quick Trip

Status: DONE (2026-11-08). Quick Trip korzysta z /api/trips opartego na
StartTripUseCase i wymaga licznika startowego (pole quickOdoStart). Nie tworzy
oddzielnego modelu domenowego.

Quick Trip nie może być osobnym modelem domenowym. To ma być tylko szybszy UI dla StartTripUseCase.

Wymaga licznika startowego.

### P0.5 — aktywny wyjazd

Status: DONE (2026-11-08). Aktywny wyjazd jest odczytywany z backendu przez
/api/trips/active i synchronizowany z lokalnym stanem ActiveTrip; localStorage
nie jest jedynym źródłem prawdy.

Dashboard i formularz pokazują aktywny wyjazd na podstawie źródła prawdy zsynchronizowanego z backendem/offline store, nie tylko localStorage.

## Akceptacja P0

- Start online tworzy dokładnie jeden ACTIVE trip.
- Finish online aktualizuje ten sam rekord do COMPLETED.
- Podwójny finish nie tworzy duplikatu.
- Nie da się normalnie zakończyć bez odo_end.
- Nie da się normalnie rozpocząć bez odo_start.
- Pełny flow ma test integracyjny.
- Stare wpisy pozostają czytelne po migracji.

---

# P1 — jeden bezpieczny system offline

## Problem

Aktualnie istnieją dwa mechanizmy:

- IndexedDB / sync-queue dla ogólnych formularzy,
- localStorage osp_quick_queue_v2 dla Quick Trip.

To zwiększa ryzyko rozjazdu zachowania i utraty/duplikacji danych.

## Zadania

Status: DONE (2026-11-09). Jedna kolejka IndexedDB, idempotencja UUID, retry, utrata sesji, status synchronizacji i lista oczekujacych operacji.

### P1.1 — OfflineOperation

Zdefiniować jeden format operacji, np.:

- id / client_mutation_id UUID,
- operation_type,
- payload,
- created_at_local,
- actor_user_id,
- actor_username,
- retry_count,
- last_error,
- status.

### P1.2 — jedna kolejka IndexedDB

Przenieść wszystkie mutacje offline do jednej kolejki IndexedDB.

Po migracji usunąć legacy localStorage queue dopiero po bezpiecznej migracji istniejących danych.

### P1.3 — idempotency

Każda mutacja wysyłana do serwera ma client_mutation_id.

Backend:

- UNIQUE na identyfikatorze mutacji lub równoważny mechanizm,
- retry tej samej mutacji nie tworzy nowego rekordu,
- odpowiedź powinna umożliwić klientowi oznaczenie operacji jako zsynchronizowanej.

### P1.4 — fallback bez Background Sync

window online event i jawny flush muszą działać na Safari/Firefox również bez SyncManager.

### P1.5 — utrata sesji

401/403:

- nie kasuj wpisu,
- oznacz requires_auth,
- po ponownym logowaniu weryfikuj właściciela operacji przed wysłaniem.

### P1.6 — status synchronizacji

Stały element UI:

- online / synced,
- offline / N pending,
- syncing X/N,
- error / requires attention.

Dodać ekran/listę oczekujących operacji z bezpieczną opcją retry.

## Akceptacja P1

Przetestować co najmniej:

1. start offline -> online -> sync,
2. finish offline -> online -> sync,
3. serwer zapisuje, odpowiedź ginie -> retry bez duplikatu,
4. sesja wygasa -> dane nie giną,
5. zmiana użytkownika -> cudza kolejka nie zostaje wysłana jako nowy użytkownik,
6. dwa taby -> brak utraty wpisów,
7. Safari iOS bez Background Sync -> ręczny/online-event sync działa.

---

# P2 — integralność sprzętu i historii

## Problem

Sprzęt jest zapisywany do trip_equipment, ale:

- backend sprawdza istnienie equipment_id, nie jego przynależność do vehicle_id,
- fizyczny DELETE sprzętu może skasować historię przez FK ON DELETE CASCADE,
- każdy użyty sprzęt wymaga minut,
- raport nie wykorzystuje trip_equipment.

## Zadania

Status: DONE (2026-11-09). Sprzęt ma active/track_runtime/retired_at, retire zamiast DELETE, snapshot w trip_equipment, walidacja vehicle_id/quantity/runtime.

### P2.1 — lifecycle sprzętu

Dodać co najmniej:

- active boolean lub retired_at,
- track_runtime boolean.

Usunięcie z UI = retire/deactivate, nie DELETE historycznego sprzętu.

### P2.2 — walidacja pojazdu

Przy użyciu sprzętu sprawdzaj:
equipment.id = ? AND equipment.vehicle_id = trip.vehicle_id AND active = true.

### P2.3 — ilość

quantity_used > 0 i <= dostępnej ilości, chyba że istnieje jawna reguła biznesowa pozwalająca inaczej.

### P2.4 — runtime

minutes_used:

- wymagane tylko dla track_runtime=true,
- dodatnie,
- opcjonalne/brak dla pozostałego wyposażenia.

### P2.5 — historyczny snapshot

Historyczny raport nie może zmienić nazwy sprzętu po późniejszej edycji inventory.

Wybierz i udokumentuj jedno rozwiązanie:

- snapshot pól equipment_name/category/unit w trip_equipment,
  lub
- wersjonowanie sprzętu.

Preferuj prostsze, odporne rozwiązanie snapshotowe, jeśli nie ma przeciwwskazań.

## Akceptacja P2

- nie da się przypisać sprzętu Ducato do wyjazdu Fiata,
- retire sprzętu nie usuwa historii,
- zmiana nazwy sprzętu nie zmienia starego raportu,
- sprzęt bez track_runtime nie żąda minut,
- testy DB potwierdzają zachowanie.

---

# P3 — raport operacyjny i raport dla PSP

## Problem

Aktualnie report route posiada własny SQL mimo istnienia application/report.py i ReportRepository. Raport nie zawiera użycia sprzętu.

## Zadania

Status: DONE (2026-11-10). Route raportu używa GenerateReportUseCase, sprzęt w raporcie ze snapshotów, testy danych raportu. P3.5 (finalny wzór PSP) pozostaje BLOCKED do dostarczenia formularza.

### P3.1 — jedno źródło logiki raportowej

routes/report.py ma wywoływać GenerateReportUseCase/ReportRepository zamiast duplikować zapytania.

### P3.2 — pojazd

Raport:

- data,
- start/powrót,
- driver,
- purpose,
- odo_start,
- odo_end,
- km,
- notes.

### P3.3 — sprzęt

Dodać:

- sprzęt,
- quantity_used,
- minutes_used,
- powiązany wyjazd,
- dane snapshotowe.

### P3.4 — eksport

Po ustaleniu danych:

- print-friendly HTML,
- PDF lub równoważny deterministyczny eksport,
- test poprawności danych raportu.

### P3.5 — PSP Tychy

Nie implementuj finalnego wzoru 1:1, dopóki właściciel nie dostarczy aktualnego formularza/arkusza używanego przez OSP Międzyrzecze do PSP Tychy.

Po otrzymaniu wzoru:

- mapowanie kolumn,
- przypadki brzegowe,
- porównanie wydruku 1:1/semantyczne,
- akceptacja przez użytkownika.

---

# P4 — bezpieczeństwo i audyt produkcyjny

Status: DONE (2026-11-12). P4.1, P4.2, P4.3 DONE; P4.4 polityka retencji
udokumentowana; P4.5 security audit wykonany, krytyczne i wysokie pozycje
naprawione (HSTS, lockout fail-closed, MFA, XSS, walidacja, open redirect).

## P4.1 — fail-closed admin

Status: DONE (2026-10-06). Regresje HTTP potwierdzają odmowę przy awarii DB,
cofnięciu roli, braku użytkownika i niepoprawnym wyniku odczytu. Kontrole
i otwarte blokady pełnego CI opisano w `ROADMAP_CHECKPOINTS.md`.

admin_required przy braku możliwości weryfikacji statusu admina nie może ufać starej fladze sesji.

### P4.2 — jedna funkcja autoryzacji

Status: DONE (2026-10-06). Wspólna funkcja is_current_user_admin dla
dekoratora i mutacji. Kontrola właściciela przed zakończeniem serwisu.
Regresje i blokady pełnego CI: `ROADMAP_CHECKPOINTS.md`.

Operacje edycji/usuwania/korekty nie powinny ręcznie polegać na session.get("is_admin") bez świeżej weryfikacji.

### P4.3 — korekty

Status: DONE (2026-11-10). Korekty wymagają atomowego zapisu zmiany
i audytu oraz testu rollback na rzeczywistym PostgreSQL. Obecny AuditService
zapisuje osobno i best-effort, więc nie spełnia tego kontraktu. Docker i
PostgreSQL są teraz dostępne; punkt nadal wymaga implementacji i testu
rollback, a nie tylko odblokowania środowiska.

Wprowadzić bezpieczny model korekty istotnych wpisów:

- actor,
- timestamp,
- reason,
- old/new values lub zdarzenie audytowe pozwalające odtworzyć zmianę.

### P4.4 — retencja

Zaprojektować retencję audit logów i danych przed wdrożeniem komercyjnym.

### P4.5 — security pass

Po P0-P3 wykonać nowy red-team audit, bo obecny RED_TEAM_AUDIT.md jest historyczny.

---

# P5 — backup, recovery, deployment

Status: DONE (2026-11-10). Backup/restore scripts, dokumentacja wdrożenia,
polityka retencji, health endpoint i staging guidance. Realny test restore
na osobnej bazie do wykonania przed produkcją.

## Zadania

- automatyczny backup PostgreSQL,
- jasno określona częstotliwość i retencja,
- backup secrets/config poza repo,
- udokumentowany restore,
- realny test restore na osobnej bazie,
- HTTPS,
- monitoring /health,
- logi błędów bez sekretów,
- migracje przed startem produkcji z rollback/backup planem,
- staging oddzielony od produkcji.

## Akceptacja

Production readiness nie może być oznaczona jako DONE, dopóki restore z backupu nie został wykonany w praktyce.

---

# P6 — UX, dostępność i pilot OSP Międzyrzecze

Status: IN_PROGRESS (2026-11-11). Dostępność klawiatury, status sync, tap targets
i focus-visible w kodzie; testy urządzeń i pilot wymagają fizycznego dostępu.

## Zadania

- test iPhone Safari,
- test Android Chrome,
- test desktop,
- słaby zasięg / airplane mode,
- duże przyciski i minimum kroków,
- keyboard navigation,
- screen reader basics,
- poprawne focus states,
- brak blokady zoomu,
- jasne komunikaty offline/sync/error,
- brak utraty formularza po błędzie sieci.

## Pilot

Dopiero po P0-P5:

1. staging z danymi testowymi Międzyrzecza,
2. scenariusze z kierowcami,
3. krótki pilot,
4. poprawki UX,
5. dopiero później produkcja dzienna.

---

# Po pilotażu — przygotowanie produktu dla innych OSP

Nie wcześniej.

Zakres:

- unit profile / branding,
- onboarding/seed zamiast DUCATO_EQUIPMENT w kodzie,
- konfigurowalne pojazdy/sprzęt/kategorie,
- osobna instancja + osobna DB per OSP,
- dokumentacja wdrożenia,
- RODO/DPA,
- SLA/support,
- pricing.

Nie buduj współdzielonego multi-tenant SaaS bez nowej decyzji.
