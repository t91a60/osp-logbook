# Plan: domknięcie kodu przed sprzedażą OSP

**Status:** aktywny — faza F0 (fundament) / F1 (bezpieczeństwo)
**Źródło usterek:** `RED_TEAM_AUDIT.md` (2026-08-12) + ustalenia z sesji roboczych (pyright/ruff/testy, czerwiec sierpień 2026)
**Zasada:** plan odzwierciedla STAN OBECNY kodu. Pozycje oznaczone `[DONE]` zostały już domknięte i potwierdzone w kodzie — nie wracamy do nich bez powodu.

---

## Zasady pracy

1. Każda pozycja `[OTWARTE]`:
   - najpierw test (regression, gdy usterka ma ścieżkę testową), potem fix;
   - po zmianie: `pyright` 0 błędów, `ruff check .` czyste, zielone testy jednostkowe + tras, jeśli dotyczy — integracyjne;
   - commit z czytelnym komunikatem (konwencja repo);
   - aktualizacja statusu w `RED_TEAM_AUDIT.md` (dokument ma być żywy).
2. Po każdej fazie: pełny przebieg CI (unit + integracyjne na Postgres/Redis).
3. Testy integracyjne wymagają Dockera — lokalnie uruchamiane przez CI lub `pytest tests/integration/`.
4. Po domknięciu każdej sekcji BEZPIECZEŃSTWO / INTEGRALNOŚĆ: przegląd zmian drugim okiem (audyt pass 3).

---

## Legenda statusów

- `[OTWARTE]` — do zrobienia
- `[WERYFIKUJ]` — stan niepewny, potwierdzić w kodzie, potem przypisać status
- `[DONE]` — zamknięte i potwierdzone

---

## F0 — Fundament i CI `[W TOKU]`

| # | Status | Zadanie | Akceptacja |
|---|--------|---------|------------|
| F0.1 | `[DONE]` | Pokrycie `coverage > 85%` (wg AGENTS.md). Dodać krok pomiaru i próg do CI. | Raport pokrycia + próg w CI zielony |
| F0.2 | `[DONE]` | CI unifikowany do venv (`.venv` tworzone w jobie, deps + ruff + pyright instalowane w venv) — pyright widzi `.venv` deterministycznie (brak spadku na środowisko domyślne). Lokalnie `python -m pyright` nadal 0 błędów. | Zielony krok pyright w CI (push na gałąź testową) |
| F0.3 | `[DONE]` | Krok pyright dodany do CI (`.github/workflows/ci.yml`), lokalnie 0 błędów | — |
| F0.4 | `[DONE]` | Notatka licencyjna: `NOTATKA_LICENCJA.md` — decyzja 2026-08-30: **MIT** (plik `LICENSE` MIT © Nikodem), `pyproject` `license = {text = "MIT"}`, BOM zależności przy wydaniu, RODO/DPA i umowa wdrożeniowa w F6 | Notatka w repo (`NOTATKA_LICENCJA.md`) |

## F1 — Bezpieczeństwo `[W TOKU]`

| # | Status | Zadanie | Plik:linia | Akceptacja |
|---|--------|---------|-----------|------------|
| B.1 | `[DONE]` | `admin_required` weryfikuje `is_admin` z bazy przy każdym żądaniu → demotion działa, brak 8h okna | `helpers.py:27-50` | Test: admin zdegradowany w bazie → kolejne żądanie 403 |
| B.2 | `[DONE]` | Enumeracja username przez timing — dummy hash wykonywany również dla nieistniejącego użytkownika | `auth.py:36-40` | Test jednostkowy z mockiem `check_password_hash` |
| B.3 | `[DONE]` | Regeneracja sesji po zalogowaniu: `_finalize_login()` = `session.clear()` + nowy `_csrf_token` + `session_started_at` (Flask 3.1.3: brak `regenerate()`) | `auth.py:74-91` | `test_session_is_regenerated_after_login` |
| B.4 | `[DONE]` | CSRF: rotacja tokenu po udanym POST (`rotate_csrf_on_success`) | `app_setup.py` | — |
| B.5 | `[DONE]` | Offline queue a wygasła sesja/CSRF: przy 401/403 wpis NIE jest kasowany — zostaje w kolejce, użytkownik dostaje powiadomienie 401/403; świeży token CSRF nadal pobierany przed flush | `sw.js` | Symulacja 403 → wpis zachowany + notyfikacja (`Semantic: nie kasuj bez śladu`) |
| B.6 | `[DONE]` | Multi-tab queue corruption — atomowy read-modify-write przez Web Locks (`navigator.locks.request('osp_quick_queue_lock')`), fallback sekwencyjny + legacy localStorage lock; `flushQueue` merge pod lockiem (nie resetuje świeżo dodanych wpisów) | `osp-quicktrip.js` (`withQueueLock`, `enqueue`, `removeFromQueueById`, `flushQueue`) | Test: dwa konteksty (jsdom/storage-mock) nie gubią wpisów (proponowany w CI front) |
| B.7 | `[DONE]` | Lockout po nieudanych próbach: licznik w cache (klucz `login_fail:{username}`, TTL), próg `LOGIN_MAX_FAILED_ATTEMPTS`, reset przy sukcesie; nieistniejący user NIE zaśmieca cache | `auth.py`, `cache` (`increment`/`delete`), `config.py` | `test_account_locks_after_max_attempts`, `test_successful_login_resets_lockout_counter`, `test_unknown_username_not_recorded_in_lockout` |
| B.8 | `[DONE]` | MFA/2FA TOTP (pyotp): 2-krokowy login (`mfa_pending_uid`), self-service `/konto/2fa` (QR SVG data URI, enable/disable z hasłem), admin `reset_2fa` w `/uzytkownicy`, hash migracji + `schema.sql`, `TOTP_ISSUER` | `auth.py`, `admin.py`, `2fa.html`, `login.html`, `users.html`, `migracja 0005` | `test_mfa_*` + `tests/test_mfa_management.py` (enable/disable/reset/403) |
| B.9 | `[DONE]` | Auto-escalation admina usunięta: login nie „naprawia" `is_admin`; legacy test zastąpiony `test_admin_username_not_auto_promoted` (brak UPDATE/audytu) | `auth.py` | Test: zdegradowany admin po zalogowaniu NIE ma `is_admin` |
| B.10 | `[DONE]` | CSP: `style-src 'self'` (bez `unsafe-inline`). Inline style → klasy (`report.css`, `print_vehicle_log.css` + utility w `main.css`); `<style>` bloki przeniesione do plików; `_skeletonLine` wyczyszczone | `app_setup.py`, `templates/*`, `static/report.css`, `static/print_vehicle_log.css` | CSP bez `unsafe-inline` w style-src; testy report/equipment/import przechodzą |
| B.11 | `[DONE]` | Nagłówki sesji: HttpOnly, SameSite=Lax, Secure w prod, 8h lifetime | `config.py` | — |
| B.12 | `[DONE]` | `AuditService` zostaje na współdzielonym poolu (`get_pool()`): decyzja udokumentowana w module (osobny pool = nieproporcjonalny koszt; audyty to krótkie pojedyncze INSERT-y) | `services/audit_service.py` | Decyzja zapisana (komentarz B.12) |
| B.13 | `[DONE]` | `AuditService` nie crashuje operacji głównej — szeroki `except Exception` + rollback. | `audit_service.py:37-42` | — |

## F2 — Integralność danych i baza `[W TOKU]`

| # | Status | Zadanie | Plik:linia | Akceptacja |
|---|--------|---------|-----------|------------|
| D.1 | `[DONE]` | `complete()` idempotentny (status == 'completed' → None) + race-safe (`UPDATE AND deleted_at IS NULL AND status != 'completed'`, `rowcount==0 → None`) | `maintenance.py:258-294` | Test: podwójny complete → None; test wyścigu |
| D.2 | `[DONE]` | **Obsługa `None` z `complete()` w route**: flash „Wpis został usunięty lub już ukończony." zamiast „Nie znaleziono wpisu serwisowego."; bez wpisu do audytu jako new completion (użytecase nie loguje przy `None`) | `routes/maintenance.py:174-180` | `test_complete_removed_or_done_entry_flashes_friendly_message` (route) + `assert_not_called` na `AuditService` (use case) |
| D.3 | `[DONE]` | Kaskada soft-delete `trip_equipment` przy usunięciu tripu | `trips.py` | Test (`call_count`/kaskada) |
| D.4 | `[DONE]` | FK `equipment_id` przy dodawaniu/edytowaniu tripu: repo `add` waliduje istnienie sprzętu (SELECT) i pomija nieistniejących; route łapie `IntegrityError` → przyjazny flash (nie 500) | `trips.py:63-67` (route) + `repositories/trips.py:67-105` | `test_add_skips_nonexistent_equipment` + istniejący `test_post_handles_integrity_error` |
| D.5 | `[DONE]` | `create_next()` zwraca NOWY wiersz (`INSERT ... RETURNING *`; wcześniej zwracał oryginał / w realnym psycopg2 `fetchone()` po INSERT bez RETURNING rzuciłby `ProgrammingError`). Uprawnienia sprawdzane na wierszu ŹRÓDŁOWYM (`get_by_id`), nie na klonie (bezpieczeństwo) | `maintenance.py:334+` + `application/maintenance.py:393-417` | `test_create_next_returns_new_row`, `test_create_next_uses_original_for_ownership_not_clone`, updatowane use-case tests |
| D.6 | `[DONE]` | Walidacja `odo_end >= odo_start` i `> 0`: schema CHECK (`chk_trips_odo_range`/non_negative), use case (`parse_positive_int_field` > 0 + `validate_odometer_range`), front `min="1"` + hint w `calculateKm`; ujemny km → ValidationError (nie 500) | `schema.sql`, `helpers.py:271,321`, `trips.html` + `app.js:305` | `test_odo_end_less_than_start_raises_validation_error`, `test_add_trip_use_case.py:88`, nowy `test_post_negative_odo_is_validation_error` |
| D.7 | `[DONE]` | Pool: `reset_pool()` zamyka także wypożyczone conns (closeall) — akceptowalne, wywoływany tylko przy awarii połączenia; `close_db()` czyta `_db_pool` bez locka — atomowy read, fallback `db.close()` przy zamienionym poolu. Decyzja udokumentowana komentarzem D.7 | `db.py:51-83, 96-101` | `test_reset_pool_and_close_db_concurrent_no_deadlock` + `test_close_db_falls_back_to_direct_close_when_pool_replaced` |
| D.8 | `[DONE]` | Schema/migrations: znaleziono dryf — `schema.sql` (v12) nie zawierało `trip_equipment.deleted_at` + `idx_trip_equip_active` (migracja 0004) → uzupełnione, wersja 13; FK bez filtra `deleted_at` (soft-delete jest zarządzany przez repo z kaskadą) — decyzja: bez rozszerzania; brak migracji danych (0001–0005 to wyłącznie DDL; świeże bazy ze `schema.sql`, istniejące idą przez Alembic). Weryfikacja stanu po-migracyjnego via CI/integration (Postgres) | `schema.sql`, `alembic/versions/0004` | Weryfikacja statyczna: spójność `schema.sql` z migracjami 0001–0005 |

## F3 — PWA / offline / UX `[W TOKU]`

| # | Status | Zadanie | Plik:linia | Akceptacja |
|---|--------|---------|-----------|------------|
| P.1 | `[DONE]` | Optimistic UI quick-trip — rollback `ActiveTrip.clear()` w catch | `osp-quicktrip.js:457-466` | — |
| P.2 | `[DONE]` | Offline fallback bez `SyncManager` (Firefox/Safari) | `app.js:171+` | — |
| P.3 | `[DONE]` | Debounce / lock na submit (2 s) | `app.js:130-134` | — |
| P.4 | `[DONE]` | `sw.js` fallback dla CSS/JS zwracał `manifest.json` (L-7) → fallback zależny od typu (`offlineAssetFallback`: pusta odpowiedź CSS/JS albo `{}` dla JSON); dodatkowo `caches.match(pathname)` (kopie bez `?v=`) przed siecią | `sw.js` | Request css/JS offline → nie zostaje serwowany manifest |
| P.5 | `[DONE]` | Navigation fallback mógł zwrócić `undefined` (L-8) → nowa strona `static/offline.html` w PRECACHE + fallback nawigacji do niej | `sw.js`, `static/offline.html` | Offline nawigacja renderuje stronę offline (bez zależności od `/` ani brakującej odpowiedzi) |
| P.6 | `[DONE]` | `loadEquipment` NIE jest wołane z `app.js` — zdefiniowane w `trips.html:426` i używane wyłącznie tam (262/271/284). Brak wywołań z `prefillFromActiveTrip` — L-5 rozwiązane na etapie B (wywołanie usunięte) | `app.js`, `trips.html` | Przegląd: brak ReferenceError w konsoli, brak martwych wywołań w `app.js` |
| P.7 | `[DONE]` | Cache-busting JEST zaimplementowany: `asset_url()` (opcjonalny `?v=mtime`, `app_setup.py:100`) + `sw_url()` (`?v=sha1(mtimes)`) + `sw.js` serwowany z `CACHE_NAME` zależnym od mtimes assetów (stara cache kasowana przy aktywacji) | `app_setup.py`, `routes/main.py` | Poprawny render po aktualizacji (wersjonowany URL + zmienny cache name) |
| P.8 | `[DONE]` | Toast stacking race (U-6) — kolejka `_toastQueue` + maks. 3 widoczne toasty, `_removeToast` z flagą `__dismissing` (brak podwójnego usuwania) | `app.js` | Test zachowania |
| P.9 | `[DONE]` | `flushQueue` nie awaituje client notification (P-1) → `await notifyClients(...)` dla `SYNC_SUCCESS`/`SYNC_SESSION_EXPIRED` | `sw.js` | Przegląd |
| P.10 | `[DONE]` | A11y: skip-to-content link (+ `id="main-content"`) w `base.html`/`base_mobile.html`, style `.skip-link` (widoczny na focus) + globalny `:focus-visible` w `main.css`/`mobile.css` | `templates/base.html`, `templates/base_mobile.html`, `static/main.css`, `static/mobile.css` | Kontrola ręczna + lighthouse |

## F4 — Produkt (backlog, po stabilizacji)

Priorytety wg `RED_TEAM_AUDIT.md` (High VALUE):
1. Dashboard „szybki dostęp" — pinowane karty statusów pojazdów.
2. Przypomnienia serwisowe (na dashboardzie na start; e-mail jako wersja 2 — wymaga SMTP w infra).
3. Eksport raportów do PDF (WeasyPrint).
4. Alerty o zaległych serwisach.
5. Wyszukiwanie (full-text po uwagach/kierowcach/celach).
6. Historia zmian (UI dla audit trail).
7. Import CSV, QR na raporcie (niski koszt, średnia wartość).

**Nie budujemy** (explicit z audytu): CRM/ERP, mikroserwisy, GraphQL, ML, blockchain, multi-tenant SaaS, natywna aplikacja mobilna, zaawansowana analityka, chatbot, Kubernetes.

---

## F5 — Kryteria gotowości do sprzedaży (Definition of Done)

Zamknięcie F1–F3 + potwierdzone:

- [x] Zero otwartych CRITICAL/HIGH z `RED_TEAM_AUDIT.md` (weryfikacja stanu dokumentu — sekcja „Weryfikacja stanu dokumentu (2026-08-30)")
- [x] `pyright` 0 błędów, `ruff` czyste, coverage ≥ 85% (CI) — CI run `33325968884`: **coverage 86.65%**, pyright 0/0, ruff clean
- [x] Unit + route + integracyjne zielone w CI (Postgres/Redis) — **550 passed, 0 failed** (PR #37); docker-build ✓
- [ ] Ręczny test offline na realnym urządzeniu (Android Chrome + Safari iOS)
- [ ] Ręczny scenariusz: demotion admina, podwójny complete, odrzucenie quick-trip, utrata sesji
- [ ] Audyt bezpieczeństwa pass 3 bez nowych CRITICAL/HIGH
- [ ] Poprawny deploy via Docker + systemd/Render z HTTPS (Session-Cookie `Secure` aktywny)
- [ ] Backup/recovery przetestowany (dodajemy do planu operacyjnego)

## F6 — Prawne i biznes (do zrobienia PO domknięciu kodu)

> Ta część będzie rozwijana wspólnie w osobnej sesji — user prosi o wytłumaczenie „jak to działa". Tu tylko szkic obszarów.

1. **RODO / GDPR** — dane osobowe w systemie (userzy, kierowcy, `added_by`, audit trail):
   - umowa powierzenia przetwarzania (DPA) z klientem-OSP,
   - podstawy prawne: art. 6 ust. 1 lit. b/c (umowa, obowiązek prawny) — do ustalenia z prawnikiem,
   - polityka retencji / rotacja logów audytu (brak — znane ograniczenie),
   - prawo do usunięcia danych a integralność audit trail (ktoś musi zdecydować, jak ubzpieczona),
   - kopia zapasowa, odzyskiwanie, procedura incydentu.
2. **Licencja** — `LICENSE` MIT (© Nikodem) vs `pyproject` „Proprietary": decyzja modelowa.
   - **ROZSTRZYGNIĘTE 2026-08-30: MIT.** `LICENSE` MIT + `pyproject` `{text = "MIT"}` + NOTATKA (F0.4) zaktualizowane.
   - MIT pozwala sprzedawać, ale i rozpowszechniać za darmo; przy sprzedaży „wdrożenie + utrzymanie + hosting" bez ingerencji w licencję — OK,
   - bezpieczniejsze komercyjnie: umowa licencyjna komercyjna (płatna licencja per-OSP) przy zachowaniu kodu MIT osobom trzecim? — zgodność z MIT trzeba zachować,
   - SLA/odpowiedzialność — MIT = brak gwarancji; w umowie wdrożeniowej jasno o czasie reakcji, backupach, zmianach.
3. **Umowa wdrożeniowa** — zakres, utrzymanie, szkolenie strażaków, model subskrypcji jednorazowy vs miesięczny.
4. **Kontakt bezpieczeństwa** (`SECURITY.md` już jest; uzupełnić o kontakt + politykę odpowiedzialnego ujawniania).
5. **Decyzja pricing/support** — po pilotażu (min. 1–2 OSP, 2–3 miesiące).

---

## Zestawienie otwartych pozycji (szybki dostęp)

**Blokery sprzedaży:** ⌁ B.1–B.13 ✓, sekcja D (D.1–D.8 ✓), F6.2 (licencja MIT) ✓. Do domknięcia: F4 (backlog produktowy), F6.1/F6.3–F6.5 (RODO/DPA, umowa wdrożeniowa, SLA, kontakt SECURITY) — poza kodem, osobna sesja.
**Bez ryzyka dla sprzedaży (dopieszczenie):** P.4–P.10 ✓, F0.1–F0.4 ✓, F5: CI zielony (550 testów, coverage 86.65%, ruff+pyright+docker build), OpenAPI `/api/openapi.json` + lista endpointów w README. Zostały testy MANUALNE (offline na urządzeniach, scenariusze) i weryfikacja deploy/backup (hosting + klik w Render).