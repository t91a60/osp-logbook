# UWAGA — DOKUMENT HISTORYCZNY

Ten audyt zachowujemy jako historię bezpieczeństwa i regresji. **Nie jest aktualnym backlogiem.**
Wiele findings oznaczonych niżej jako NEW zostało później naprawionych, a aktualne priorytety produktu zmieniły się po analizie procesu OSP Międzyrzecze.

Przed pracą czytaj:
1. `PRODUCT_SCOPE.md`
2. `AGENTS.md`
3. `HERMES_PLAN.md`
4. `SECURITY.md`

Jeżeli chcesz ponownie audytować projekt, sprawdzaj aktualny kod i twórz nowy pass zamiast automatycznie implementować stare findings.

---

# OSP Log — Red-Team Bug Hunt & Innovation Audit (Second Pass)

**Data:** 2026-08-12
**Zakres:** Pełny red-team audit backend, frontend, security, data integrity, UX, accessibility, performance

---

## Executive Summary

Drugi pass ujawnił **28 nowych problemów** (16 backend, 12 frontend/SW), z czego **4 CRITICAL**, **8 HIGH**, **12 MEDIUM**. Poprzedni audit nie wykrył problemów z race conditions w pool'u połączeń, optimistic UI bez rollback, session fixation, ani username enumeration. Najpoważniejsze: `is_admin` sprawdzany z cache'owanej sesji (revocation nie działa), race between `complete()` i `delete()` maintenance, oraz optimistic UI w quick-trip nigdy nie jest cofane po odrzuceniu przez serwer.

---

## Critical Findings

### CRITICAL-1: `is_admin` sprawdzany z cache'owanej sesji — revocation nie działa

**Status:** NEW FINDING

**Gdzie:** `helpers.py:27`, `auth.py:71`, `admin.py:152`

**Problem:** `admin_required` sprawdza `session.get("is_admin")`, który jest ustawiany przy logowaniu i przechowywany w cookie. Jeśli admin zostanie pozbawiony uprawnień w bazie danych, zachowuje pełny dostęp do wygaśnięcia sesji (do 8 godzin).

**Scenariusz:** Admin X zostaje zwolniony. Administrator Y usuwa mu `is_admin` w bazie. Admin X nadal ma dostęp przez kolejne 8 godzin.

**Impact:** Naruszenie bezpieczeństwa — utracone uprawnienia nie są egzekwowane.

**Confidence:** HIGH

---

### CRITICAL-2: Race condition `complete()` vs `delete()` w maintenance

**Status:** NEW FINDING

**Gdzie:** `repositories/maintenance.py:263-285` vs `168-186`

**Problem:** `complete()` robi SELECT, potem UPDATE z `AND deleted_at IS NULL`. Jeśli `delete()` wykona się między SELECT a UPDATE, `complete()` zwraca stare dane (entry już nie istnieje, ale UPDATE nie trafia żadnych wierszy). Caller thinks that maintenance was completed, but it was actually deleted.

**Scenariusz:** Dwa użytkownicy jednocześnie — jeden completeuje, drugi usuwa serwis.

**Impact:** Fałszywy sukces — system pokazuje "serwis ukończony" dla usuniętego wpisu.

**Confidence:** HIGH

---

### CRITICAL-3: Optimistic UI quick-trip nigdy nie jest cofane po odrzuceniu

**Status:** NEW FINDING

**Gdzie:** `static/js/osp-quicktrip.js:405-434`

**Problem:** `handleQuickTripConfirm` zapisuje do ActiveTrip i renderuje kartę PRZED requestem do serwera. Jeśli serwer odrzuci (np. walidacja), kod kolejkuje do retry ale NIGDY nie wywołuje `ActiveTrip.clear()`. Użytkownik widzi aktywną kartę wyjazdu dla wyjazdu, który serwer nigdy nie zaakceptował.

**Scenariusz:** Użytkownik klika "Zakończ wyjazd" z nieprawidłowymi danymi. Serwer zwraca błąd. Karta wyjazdu nadal jest widoczna.

**Impact:** Stale data w UI — użytkownik widzi wyjazd, który nie istnieje w bazie.

**Confidence:** HIGH

---

### CRITICAL-4: Session fixation — brak regeneracji ID sesji

**Status:** NEW FINDING

**Gdzie:** `auth.py:67-74`

**Problem:** `session.clear()` czyści dict sesji, ale nie generuje nowego identyfikatora sesji. Cookie pozostaje to samo. If atakownik może ustawić cookie na przeglądarce ofiary (np. przez injection na subdomenie), sesja przetrwa logowanie.

**Scenariusz:** Atakownik injectuje cookie sesji na subdomenie. Ofiara loguje się. Cookie atakownika pozostaje aktywne.

**Impact:** Przejęcie sesji użytkownika.

**Confidence:** MEDIUM (Flask `session.clear()` nadpisuje dane, ale sam cookie nie jest regenerowany)

---

## High Priority Findings

### HIGH-1: `reset_pool()` race z checked-out connections

**Status:** NEW FINDING

**Gdzie:** `db.py:51-59, 62-80`

**Problem:** `reset_pool()` wywoływany przy błędzie połączenia wywołuje `closeall()` na starym pool'u, ale connections checked out przez inne wątki nie są zamykane. Te connection'y są potem zwracane do nowego pool'u, który ich nie rozpoznaje.

**Impact:** Wyciek connection'ów, potencjalne błędy maxconn tracking.

**Confidence:** HIGH

---

### HIGH-2: `complete()` nie jest idempotentny

**Status:** NEW FINDING

**Gdzie:** `repositories/maintenance.py:258-290`

**Problem:** `complete()` nie sprawdza `status` przed UPDATE. Jeśli entry jest już `completed`, UPDATE nic nie zmienia, ale caller dostaje "sukces". Nie da się odróżnić "właśnie ukończono" od "już było ukończone".

**Impact:** Fałszywy feedback dla użytkownika, potencjalne podwójne powiadomienia.

**Confidence:** HIGH

---

### HIGH-3: `create_next()` zwraca oryginalny wiersz, nie nowy

**Status:** NEW FINDING

**Gdzie:** `repositories/maintenance.py:345`

**Problem:** Po INSERT nowego wiersza, funkcja zwraca `row` — oryginalny wiersz z SELECT. Caller nie może uzyskać ID nowego wiersza.

**Impact:** Nie da się przekierować na nowy wpis po utworzeniu.

**Confidence:** HIGH

---

### HIGH-4: `AuditService.log()` może crashować główną operację

**Status:** NEW FINDING

**Gdzie:** `services/audit_service.py:39`

**Problem:** Łapie tylko `psycopg2.Error`. Jeśli `get_pool()` rzuci `RuntimeError` (brak `DATABASE_URL`) lub `OSError`, exception propaguje i crashuje operację, która wywołała audit.

**Impact:** Brak `DATABASE_URL` crashuje każdą operację, nie tylko audit.

**Confidence:** HIGH

---

### HIGH-5: Offline queue traci dane przy wygaśnięciu sesji

**Status:** NEW FINDING

**Gdzie:** `static/app.js:138,146`, `static/sw.js:115,126-136`

**Problem:** CSRF token jest przechwytywany raz i zapisywany w IndexedDB. Przy reconnect sesja może wygasnąć. Stary token jest odrzucany przez serwer (403), a element kolejki jest kasowany bez powiadomienia użytkownika.

**Impact:** Utrata danych offline — wpisy w kolejce znikają bez śladu.

**Confidence:** HIGH

---

### HIGH-6: Multi-tab queue corruption

**Status:** NEW FINDING

**Gdzie:** `static/js/osp-quicktrip.js:67-78, 110-114`

**Problem:** `loadQueue`/`saveQueue` używają plain localStorage read-modify-write bez locking. Dwie otwarte karty mogą nadpisać dane jedna drugiej.

**Impact:** Utrata elementów kolejki offline.

**Confidence:** HIGH

---

### HIGH-7: Username enumeration via timing

**Status:** NEW FINDING

**Gdzie:** `backend/routes/auth.py:36-40`

**Problem:** Gdy username nie istnieje, `check_password_hash` nie jest wywoływany (short-circuit). Różnica czasowa między "username istnieje, złe hasło" (~100ms bcrypt) a "username nie istnieje" (natychmiast) pozwala na enumerated usernames.

**Impact:** Atakownik może ustalić listę istniejących użytkowników.

**Confidence:** MEDIUM

---

### HIGH-8: `audit_service.py` dzieli pool z aplikacją

**Status:** NEW FINDING

**Gdzie:** `services/audit_service.py:24`

**Problem:** Audit używa tego samego pool'u (5 connectionów) co reszta aplikacji. Burst audit writes może wyczerpać pool.

**Impact:** Brak connectionów dla żądań aplikacji.

**Confidence:** MEDIUM

---

## Medium / Low Findings

| # | Priorytet | Status | Plik:linia | Problem |
|---|-----------|--------|------------|---------|
| M-1 | MEDIUM | NEW | `db.py:51-59` | `putconn()` failure — connection leak (brak `db.close()` fallback) |
| M-2 | MEDIUM | NEW | `db.py:91` | `close_db()` czyta `_db_pool` bez lock — race z `reset_pool()` |
| M-3 | MEDIUM | NEW | `trips.py:63-67` | Brak walidacji FK na `equipment_id` — raw FK violation przy usuniętym sprzęcie |
| M-4 | MEDIUM | NEW | `trips.py:189` | Soft-delete trip zostawia orphans w `trip_equipment` (brak `deleted_at`) |
| M-5 | MEDIUM | NEW | `maintenance.py:258-290` | `complete()` nie sprawdza statusu — double-complete akceptowane |
| M-6 | MEDIUM | NEW | `app_setup.py:88-91` | CSRF token nie jest rotowany — persistuje przez całą sesję |
| M-7 | MEDIUM | NEW | `auth.py:47-65` | Admin auto-escalation przy logowaniu — defeated demotion |
| M-8 | MEDIUM | NEW | `app.js:130-135` | Double-submit race condition — brak debounce na formie |
| M-9 | MEDIUM | NEW | `app.js:141` | SyncManager Chrome-only — Firefox/Safari offline queue nie działa |
| M-10 | MEDIUM | NEW | `app.js:279-290` | Brak walidacji odo_end < odo_start — ujemny km przesłany do serwera |
| L-1 | LOW | NEW | `db.py:74` | `reset_pool()` na ostatniej próbie — niepotrzebny |
| L-2 | LOW | NEW | `db.py:71` | Retry łapie tylko `OperationalError`/`InterfaceError` |
| L-3 | LOW | NEW | `app.js:283` | Odo hint nie pokazuje gdy start=0 |
| L-4 | LOW | NEW | `app.js:604-613` | Corrupted localStorage nie jest czyszczony |
| L-5 | LOW | FIXED 2026-08-30 | `app.js:872` | `loadEquipment` nie istnieje — ReferenceError (usunięte wywołanie; funkcja zdefiniowana w `trips.html:426` i używana wyłącznie tam) |
| L-6 | LOW | NEW | `app.js:256` | Auto-save na `change` — missed keystroke-only changes |
| L-7 | LOW | FIXED 2026-08-30 | `sw.js:47` | Fallback dla CSS/JS zwraca manifest.json (teraz `offlineAssetFallback` wg typu + match kopii bez `?v=`) |
| L-8 | LOW | FIXED 2026-08-30 | `sw.js:65` | Navigation fallback może zwrócić undefined (fallback do `/static/offline.html`, precache) |
| L-9 | LOW | NEW | `auth.py:67-74` | Brak regeneracji session ID (session fixation) |
| L-10 | LOW | NEW | `auth.py:17-20` | Brak per-account lockout |
| L-11 | LOW | NEW | `maintenance.py:345` | `create_next()` zwraca oryginalny wiersz |
| L-12 | LOW | NEW | `maintenance.py:54` | `conn.commit()` wewnątrz cursor context |

---

## Security Findings

| # | Priorytet | Status | Opis |
|---|-----------|--------|------|
| S-1 | CRITICAL | NEW | `is_admin` z cache'owanej sesji — revocation nie działa |
| S-2 | HIGH | NEW | Session fixation — brak regeneracji ID |
| S-3 | HIGH | NEW | Username enumeration via timing |
| S-4 | MEDIUM | NEW | CSRF token nie rotowany |
| S-5 | MEDIUM | NEW | Admin auto-escalation |
| S-6 | LOW | NEW | CSP unsafe-inline dla stylów |

---

## Data Integrity Findings

| # | Priorytet | Opis |
|---|-----------|------|
| D-1 | HIGH | Race `complete()` vs `delete()` — stale data returned |
| D-2 | MEDIUM | Soft-delete trip nie kasuje `trip_equipment` — orphans |
| D-3 | MEDIUM | `create_next()` zwraca oryginalny wiersz |
| D-4 | MEDIUM | Brak walidacji FK na `equipment_id` |
| D-5 | LOW | `init_db()` commituje pustą transakcję |

---

## UX Findings

| # | Priorytet | Opis |
|---|-----------|------|
| U-1 | HIGH | Optimistic UI quick-trip nigdy nie cofa się po odrzuceniu |
| U-2 | MEDIUM | Double-submit — brak debounce |
| U-3 | MEDIUM | Offline queue traci dane przy wygaśnięciu sesji |
| U-4 | MEDIUM | Multi-tab queue corruption |
| U-5 | LOW | Odo hint nie pokazuje gdy start=0 |
| U-6 | LOW | FIXED 2026-08-30 | Toast stacking race (kolejka `_toastQueue`, maks. 3 widoczne, brak podwójnego usuwania) |
| U-7 | LOW | Auto-save nie łapie keystroke-only changes |

---

## Accessibility Findings

| # | Priorytet | Opis |
|---|-----------|------|
| A-1 | LOW | `user-scalable=no` usunięte (NAPRAWIONE w poprzednim audycie) |
| A-2 | LOW | FIXED 2026-08-30 | Brak skip-to-content link (dodany w `base.html`/`base_mobile.html` + style `.skip-link`) |
| A-3 | LOW | FIXED 2026-08-30 | Focus states mogłyby być wyraźniejsze (dodany globalny `:focus-visible`) |

---

## Performance Findings

| # | Priorytet | Opis |
|---|-----------|------|
| P-1 | MEDIUM | FIXED 2026-08-30 | `flushQueue` w SW nie awaituje client notification (`await notifyClients(...)`) |
| P-2 | LOW | FIXED 2026-08-30 | Static asset cache-first nie aktualizuje po deployu (cache-busting: `asset_url`/`sw_url` + `CACHE_NAME` z mtimes assetów) |
| P-3 | LOW | FIXED 2026-08-30 | Auto-refresh starej karty może dostać nowy HTML z starym JS (wersjonowane assety + rotacja cache name) |

---

## Reliability Findings

| # | Priorytet | Opis |
|---|-----------|------|
| R-1 | HIGH | `reset_pool()` race z checked-out connections |
| R-2 | MEDIUM | `putconn()` failure — connection leak |
| R-3 | MEDIUM | `close_db()` race z `reset_pool()` |
| R-4 | LOW | `reset_pool()` na ostatniej próbie |

---

## Product Gaps

1. **Brak widoku "szybki przegląd"** — Strażak w terenie potrzebuje natychmiastowego dostępu do numerów alarmowych, lokalizacji sprzętu, statusu pojazdów
2. **Brak przypomnień o serwisie** — System wie kiedy serwis jest zaległy, ale nie powiadamia
3. **Brak eksportu do PDF** — Raporty są tylko online
4. **Brak widoku "offline-first"** — Aplikacja ma PWA, ale main page nie działa offline

---

## Innovation Backlog

| # | Idea | Problem | Rozwiązanie | Value | Complexity | Priority |
|---|------|---------|-------------|-------|------------|----------|
| 1 | Dashboard "szybki dostęp" | Strażak w terenie potrzebuje natychmiastowych info | Pinowane karty z statusem pojazdów na głównym ekranie | 9 | 3 | HIGH VALUE |
| 2 | Automatyczne przypomnienia serwisowe | Zapominanie o przeglądach | Email/SMS przed terminem +7/-1 dzień | 8 | 4 | HIGH VALUE |
| 3 | Eksport do PDF | Potrzeba wydruku raportów | Server-side rendering do PDF (WeasyPrint) | 7 | 5 | HIGH VALUE |
| 4 | Offline full functionality | Brak dostępu w terenie | Cache WSZYSTKICH stron w SW, IndexedDB jako primary store | 6 | 7 | MEDIUM |
| 5 | Szybkie akcje z dashboard | Za dużo kliknięć | Quick actions: dodaj tankowanie, dodaj serwis jednym kliknięciem | 8 | 4 | HIGH VALUE |
| 6 | Historia zmian | Brak audit trail UI | Widok zmian dla każdego rekordu | 5 | 5 | MEDIUM |
| 7 | QR kod na raporcie | Potrzeba szybkiego udostępnienia | QR z linkiem do raportu online | 4 | 2 | MEDIUM |
| 8 | Wyszukiwanie | Brak search | Full-text search po uwagach, kierowcach, celach | 6 | 4 | MEDIUM |
| 9 | Alerty o zaległych serwisach | Brak powiadomień | Push notifications lub email alerts | 7 | 5 | HIGH VALUE |
| 10 | Import CSV | Brak importu danych | Import tankowań/wyjazdów z CSV | 5 | 4 | MEDIUM |

---

## Quick Wins (dużo wartości, mały nakład)

1. **Fix `is_admin` check** — dodać `SELECT is_admin FROM users WHERE id = %s` w `admin_required` (lub cache z TTL 60s)
2. **Fix optimistic UI rollback** — dodać `ActiveTrip.clear()` w catch blocku `handleQuickTripConfirm`
3. **Add debounce na submit** — 500ms guard w `submitForm`
4. **Fix username enumeration** — zawsze wywołuj `check_password_hash` (z fake hash gdy user nie istnieje)
5. **Fix `loadEquipment` ReferenceError** — usunąć wywołanie z `prefillFromActiveTrip`

---

## Things We Should NOT Build

1. **Pełny CRM/ERP** — to jest logbook, nie system zarządzania
2. **Mikroserwisy** — monolith jest OK dla jednej OSP
3. **GraphQL** — REST wystarcza
4. **Machine learning** — nie ma potrzeby
5. **Blockchain** — absurdalne
6. **Multi-tenant SaaS** — aplikacja jest dla jednej OSP
7. **Pełna aplikacja mobilna natywna** — PWA wystarczy
8. **Zaawansowana analityka** — Excel wystarczy dla jednej OSP
9. **Chatbot / AI assistant** — przerost formy nad treścią
10. **Kubernetes** — Docker Compose wystarczy

---

## Top 10 Recommendations

1. **Fix `is_admin` stale session** — CRITICAL, natychmiast
2. **Fix optimistic UI rollback** — CRITICAL, natychmiast
3. **Fix race condition complete/delete** — CRITICAL, natychmiast
4. **Fix username enumeration** — HIGH, szybko
5. **Fix offline queue CSRF** — HIGH, przed release
6. **Add debounce na formularze** — MEDIUM, quick win
7. **Fix `create_next` return value** — MEDIUM, quick win
8. **Add autom przypomnienia serwisowe** — HIGH VALUE, medium effort
9. **Dashboard "szybki dostęp"** — HIGH VALUE, medium effort
10. **Eksport do PDF** — HIGH VALUE, higher effort

---

## Weryfikacja stanu dokumentu (2026-08-30)

Wszystkie findings powyżej mają status "NEW" w oryginalnym zapisie z 2026-08-12. Poniższe mapowanie odzwierciedla stan kodu i planu (`PLAN_DOMKNIECIE_KODU.md`, sekcje F1–F3) na dzień weryfikacji. Kod domknięto w commitach `780ac66`, `a8a8c1e`, `bfcb203` (+ merge `7c43ca9`).

### CRITICAL / HIGH — zamknięte (FIXED)

| # | Priorytet | Zamknięte przez | Uwagi |
|---|-----------|----------------|-------|
| CRITICAL-1 | CRITICAL | B.1 | `admin_required` czyta `is_admin` z bazy przy każdym żądaniu — demotion działa natychmiast |
| CRITICAL-2 | CRITICAL | D.1 | `complete()` atomowe + `rowcount==0 → None`, brak fałszywego sukcesu po `delete()` |
| CRITICAL-3 | CRITICAL | D.2 / P.1 | `ActiveTrip.clear()` w catch — optimistic UI po odrzuceniu jest cofane |
| CRITICAL-4 | CRITICAL | B.3 | Regeneracja sesji + rotacja CSRF po zalogowaniu |
| HIGH-1 | HIGH | D.7 | `reset_pool()` zamyka także wypożyczone conns; wywoływany tylko przy awarii |
| HIGH-2 | HIGH | D.1 | `complete()` idempotentny (podwójny complete → None) |
| HIGH-3 | HIGH | D.5 | `create_next()` zwraca NOWY wiersz (`RETURNING *`); uprawnienia na wierszu źródłowym |
| HIGH-4 | HIGH | B.13 | `AuditService` — szeroki `except Exception` + rollback, nie crashuje operacji głównej |
| HIGH-5 | HIGH | B.5 | Offline queue: 401/403 nie kasuje wpisu, notyfikacja użytkownika, świeży token przed flush |
| HIGH-6 | HIGH | B.6 | Web Locks (`navigator.locks.request`) — atomowy read-modify-write kolejki |
| HIGH-7 | HIGH | B.2 | Dummy hash dla nieistniejącego użytkownika — brak enumeracji przez timing |
| HIGH-8 | HIGH | B.12 (decyzja) | Wspólny pool dla auditu — decyzja udokumentowana w module; ryzyko akceptowane |

### Tabele S / D / U / R / M / L — status

- **S-1→B.1, S-2→B.3, S-3→B.2, S-4→B.4, S-5→B.9, S-6→B.10** — FIXED.
- **D-1→D.1, D-2→D.3, D-3→D.5, D-4→D.4, D-5→D.8** — FIXED.
- **U-1→D.2, U-2→P.3, U-3→B.5, U-4→B.6, U-5→D.6, U-6→P.8** — FIXED.
- **R-1→D.7, R-2→D.7, R-3→D.7, R-4→D.7** — FIXED.
- **M-1→D.7, M-2→D.7, M-3→D.4, M-4→D.3, M-5→D.1, M-6→B.4, M-7→B.9, M-8→P.3, M-9→P.2, M-10→D.6** — FIXED.
- **L-1→D.7, L-3→D.6, L-5 (FIXED), L-7→P.4, L-8→P.5, L-9→B.3, L-10→B.7, L-11→D.5** — FIXED.

### Pozostałe otwarte (LOW, nie blokują publikacji — do backlogu P4)

| # | Priorytet | Zagadnienie | Plan |
|---|-----------|-------------|------|
| L-2 | LOW | `db.py` retry łapie wyłącznie `OperationalError`/`InterfaceError` | do rozszerzenia |
| L-4 | LOW | Uszkodzony `localStorage` nie jest czyszczony | do rozszerzenia |
| L-6 (= U-7) | LOW | Auto-save na `change` — nie łapie keystroke-only | do przemyślenia (samodzielny zapis button) |
| L-12 | LOW | `conn.commit()` wewnątrz cursor context (`maintenance.py:54`) | kosmetyka |
