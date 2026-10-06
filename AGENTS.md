# AGENTS.md — OSP Logbook: instrukcja nadrzędna dla agentów

## 1. Misja produktu

OSP Logbook jest operacyjną, mobilną książką ewidencji pojazdów i sprzętu dla OSP Międzyrzecze.

Najważniejszy cel: strażak ma szybko i bezpiecznie zarejestrować wyjazd, stan licznika, kierowcę, użycie sprzętu i dane potrzebne do późniejszego rozliczenia/raportu. Aplikacja ma zmniejszać liczbę czynności, a nie tworzyć dodatkową biurokrację.

Pierwsze wdrożenie produkcyjne jest wyłącznie dla OSP Międzyrzecze. Kod ma być projektowany tak, aby później można było wdrożyć osobną instancję dla innych jednostek OSP bez hardkodowania danych Międzyrzecza.

Przed zmianą kodu przeczytaj w tej kolejności:
1. PRODUCT_SCOPE.md — definicja produktu i reguły domenowe.
2. HERMES_PLAN.md — aktualna kolejność prac.
3. SECURITY.md — wymagania i znane blokery bezpieczeństwa.
4. CONTRIBUTING.md — zasady techniczne.
5. Aktualny kod i testy.

README.md jest dokumentacją użytkowo-techniczną. RED_TEAM_AUDIT.md jest historycznym audytem i nie jest aktualną listą priorytetów. PLAN_DOMKNIECIE_KODU.md jest tylko wskaźnikiem do aktualnego planu.

Jeżeli dokumentacja i kod są sprzeczne, nie zgaduj. Najpierw ustal rzeczywisty stan kodu i testów, a następnie zaktualizuj dokumentację razem ze zmianą.

## 2. Niezmienne zasady domenowe

### Jeden fizyczny wyjazd = jeden rekord

Docelowy cykl życia:
- ACTIVE — pojazd wyjechał; znamy pojazd, kierowcę, datę/czas, cel i licznik startowy.
- COMPLETED — ten sam rekord został zakończony; znamy czas powrotu, licznik końcowy i opcjonalne użycie sprzętu.
- CORRECTED / correction metadata — ewentualna poprawka administracyjna musi pozostawić ślad w audycie.

Nie twórz drugiego rekordu tylko dlatego, że strażak wrócił i uzupełnia dane.

### Licznik

Dla normalnego przepływu:
- start wyjazdu wymaga odo_start,
- zakończenie wymaga odo_end,
- odo_end >= odo_start,
- zmiana licznika musi być walidowana również po stronie serwera,
- ostatni znany licznik pojazdu powinien pomagać użytkownikowi wykryć oczywistą pomyłkę.

Brak licznika może być obsłużony tylko jako świadomy wyjątek administracyjny z powodem; nie jako normalna ścieżka.

### Sprzęt

- sprzęt jest przypisany do konkretnego pojazdu,
- wyjazd może użyć tylko aktywnego sprzętu przypisanego do tego pojazdu,
- ilość użyta nie może przekraczać dostępnej ilości bez świadomego wyjątku,
- czas pracy w minutach jest wymagany tylko dla sprzętu, dla którego ewidencjonujemy czas pracy,
- usunięcie/wycofanie sprzętu nie może usuwać historii użycia,
- zmiana nazwy lub parametrów sprzętu nie może fałszować historycznego raportu; rozważ snapshot danych użytego sprzętu albo wersjonowanie.

### Historia

Danych ewidencyjnych nie kasujemy fizycznie bez bardzo mocnego powodu. Preferuj soft-delete/retire i audit trail.

## 3. Offline-first jest wymaganiem podstawowym

Aplikacja musi być używalna podczas braku internetu.

Docelowo istnieje jedna spójna kolejka operacji offline. Nie utrzymuj osobnych, konkurujących mechanizmów localStorage/IndexedDB dla tego samego procesu.

Każda mutacja offline musi:
- mieć unikalny client_mutation_id/UUID,
- być idempotentna na serwerze,
- przechowywać typ operacji, czas lokalny, użytkownika oraz potrzebne dane,
- pozostać w kolejce po błędzie auth/CSRF lub błędzie sieci,
- mieć jawny status: oczekuje / synchronizuje / zsynchronizowano / wymaga interwencji,
- synchronizować się po odzyskaniu internetu także bez Background Sync API,
- nie tworzyć duplikatu, gdy serwer zapisał operację, ale klient nie otrzymał odpowiedzi.

Użytkownik ma zawsze widzieć czy dane są:
- ONLINE i zsynchronizowane,
- OFFLINE i oczekują,
- w trakcie synchronizacji,
- zablokowane błędem wymagającym działania.

Nie pokazuj sukcesu zapisu do serwera, jeżeli wpis istnieje wyłącznie lokalnie. Komunikat musi jasno rozróżniać "zapisano lokalnie" od "zsynchronizowano z serwerem".

## 4. Raportowanie jest częścią rdzenia produktu

Raport ma wynikać z tych samych danych co logbook, bez ręcznego przepisywania.

Musi obejmować co najmniej:
- pojazd,
- datę i czas wyjazdu/powrotu,
- kierowcę,
- cel,
- licznik start/koniec,
- przebieg,
- uwagi,
- użyty sprzęt,
- ilość,
- minuty pracy tam, gdzie dotyczą.

Finalny układ dokumentu dla PSP Tychy należy odwzorować dopiero po dostarczeniu aktualnego wzoru używanego przez OSP Międzyrzecze. Nie wymyślaj formularza 1:1 bez źródła.

## 5. UX i dostępność

Projektuj mobile-first dla sytuacji operacyjnej:
- możliwie mało kroków,
- duże pola i cele dotykowe,
- proste polskie komunikaty,
- czytelny kontrast,
- pełna obsługa klawiaturą i screen readerem,
- brak zależności od koloru jako jedynego sygnału,
- ważne akcje z potwierdzeniem lub możliwością cofnięcia,
- żadnych cichych błędów ani cichej utraty danych.

Preferuj szybkie wybory i wartości domyślne nad długimi formularzami, ale nigdy kosztem integralności danych.

## 6. Bezpieczeństwo

To aplikacja przechowująca dane operacyjne i dane osobowe strażaków. Bezpieczeństwo jest ważniejsze niż wygoda administratora.

Zasady:
- autoryzacja uprzywilejowana ma być fail-closed,
- nie ufaj fladze is_admin tylko dlatego, że jest w sesji,
- wszystkie mutacje wymagają autoryzacji i CSRF,
- wszystkie zapytania SQL parametryzowane,
- sekrety wyłącznie z bezpiecznej konfiguracji środowiska,
- MFA/TOTP i lockout pozostają wspierane,
- operacje administracyjne i korekty są audytowane,
- logi nie mogą ujawniać sekretów, haseł, TOTP ani pełnych danych sesji.

Nie obniżaj bezpieczeństwa po to, aby "na chwilę działało".

## 7. Architektura

Aktualny stack jest właściwy:
- Python 3.12,
- Flask,
- Jinja + vanilla JS/PWA,
- PostgreSQL,
- Redis,
- psycopg2/raw SQL,
- Alembic,
- pytest,
- Ruff,
- Pyright,
- Docker/Gunicorn.

Nie przepisuj aplikacji do Reacta, FastAPI, ORM czy mikroserwisów bez jednoznacznego wymagania i uzasadnienia.

Docelowy przepływ:
HTTP route -> application use case -> repository -> PostgreSQL/Redis.

Nowa logika biznesowa nie powinna trafiać do route. Nowy SQL nie powinien trafiać do route, jeśli można go umieścić w repozytorium. Istniejący legacy SQL w routes migruj stopniowo przy pracy nad danym obszarem; nie wykonuj wielkiego refactoru bez wartości produktowej.

## 8. Tryb pracy agenta

Przed implementacją zadania:
1. przeczytaj powiązany kod, migracje i testy,
2. opisz aktualny przepływ danych,
3. wskaż ryzyka utraty danych, bezpieczeństwa i kompatybilności,
4. zaplanuj minimalny zestaw zmian,
5. dodaj/zmień testy regresji,
6. dopiero potem zmieniaj kod.

Po zmianie:
- Ruff musi być czysty,
- Pyright musi być czysty,
- właściwe testy muszą przechodzić,
- dla zmian bazy dodaj migrację Alembic i test migracji/integracji,
- dla zmian offline sprawdź scenariusze retry, duplicate delivery, utratę sesji i powrót internetu,
- zaktualizuj PRODUCT_SCOPE.md/HERMES_PLAN.md tylko jeśli zmieniła się decyzja produktowa lub status etapu.

Nie wykonuj masowych zmian formatowania przy okazji małego zadania.

Nie zmieniaj publicznego zachowania bez testu lub jawnej decyzji.

## 9. Priorytety

Kolejność ważności:
1. brak utraty lub duplikacji danych,
2. poprawny cykl wyjazdu start -> powrót,
3. poprawne liczniki i użycie sprzętu,
4. offline i bezpieczna synchronizacja,
5. raport zgodny z realnym obiegiem OSP,
6. bezpieczeństwo i odzyskiwanie po awarii,
7. prostota UX,
8. dopiero potem dodatkowe funkcje.

## 10. Czego nie budujemy bez nowej decyzji

- Discord/bot/chat,
- AI assistant w aplikacji,
- CRM/ERP,
- system dysponowania jednostką,
- rozbudowany system kadrowy,
- social features,
- blockchain,
- GraphQL,
- Kubernetes,
- mikroserwisy,
- natywna aplikacja mobilna,
- multi-tenant SaaS współdzielący jedną bazę.

Przygotowanie do sprzedaży oznacza na tym etapie konfigurowalny produkt uruchamiany jako osobna instancja i osobna baza dla każdej OSP.

## 11. Definicja sukcesu

OSP Logbook jest gotowy do pilotażu produkcyjnego, gdy kierowca może:
- rozpocząć wyjazd w kilka sekund,
- zrobić to bez internetu,
- wrócić i zakończyć ten sam wyjazd,
- wpisać licznik i użycie sprzętu,
- zobaczyć jednoznaczny status synchronizacji,
- a administrator może wygenerować kompletny raport bez ręcznego przepisywania danych.

Dopiero po stabilnym pilotażu w OSP Międzyrzecze projekt przechodzi do etapu przygotowania wdrożeń dla innych jednostek.
