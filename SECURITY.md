# Security Policy — OSP Logbook

## Cel

OSP Logbook przechowuje dane osobowe użytkowników oraz dane operacyjne dotyczące pojazdów, wyjazdów, sprzętu, tankowań i serwisu. Bezpieczeństwo i integralność historii mają pierwszeństwo przed wygodą administratora.

## Zgłaszanie podatności

- Nie publikuj podatności jako publicznego issue.
- Zgłoś ją bezpośrednio właścicielowi/maintainerowi projektu.
- Podaj opis, kroki reprodukcji, wpływ i — jeśli to możliwe — minimalny PoC bez danych produkcyjnych.
- Nie testuj destrukcyjnie na danych produkcyjnych jednostki.

## Aktualnie wdrożone mechanizmy

### Authentication

- hasła hashowane przez Werkzeug,
- sesje Flask,
- HttpOnly,
- SameSite=Lax,
- Secure cookies w produkcji/HTTPS,
- limit czasu sesji,
- TOTP/MFA,
- lockout po nieudanych próbach,
- dummy password hash ograniczający timing enumeration.

### CSRF i request security

- CSRF dla mutacji,
- rotacja tokenu po udanych mutacjach,
- HMAC compare,
- rate limiting,
- Redis jako backend limiter/cache w produkcji.

### Headers

- CSP z nonce dla skryptów,
- style-src self,
- X-Frame-Options DENY,
- X-Content-Type-Options nosniff,
- Referrer-Policy,
- Permissions-Policy.

### Database

- parametryzowany SQL psycopg2,
- walidacja identyfikatorów SQL w helperach,
- Alembic migrations,
- soft-delete dla głównych wpisów wyjazd/tankowanie/serwis.

### Infrastructure

- Docker non-root user,
- sekrety przez environment variables,
- PostgreSQL,
- Redis,
- health endpoint.

## Aktualne blokery bezpieczeństwa przed produkcją

Poniższe elementy mają być traktowane jako otwarte do czasu ich zamknięcia i testów:

1. DONE (2026-10-06): admin_required działa fail-closed. Błąd DB usuwa starą
   flagę sesji i odrzuca operację; wymagany jest świeży odczyt boolean TRUE.
   Regresje HTTP: `tests/test_admin_authorization.py`.
2. DONE (2026-10-06): mutacje wyjazdów/tankowań/serwisu używają wspólnej
   is_current_user_admin zamiast session.get("is_admin"). Kontrola właściciela
   poprzedza zapis zakończenia serwisu. Regresje: `tests/test_mutation_authorization.py`.
3. Offline mutations wymagają pełnej idempotency i ochrony przed duplikacją przy retry.
4. Offline queue musi być powiązana z użytkownikiem, aby wpis utworzony przez A nie został wysłany jako B po zmianie sesji.
5. Usuwanie sprzętu/pojazdu nie może niszczyć historycznej ewidencji.
6. Potrzebny jest ponowny security/red-team pass po przebudowie trip/offline/report.
7. Backup/restore musi zostać realnie przetestowany przed produkcją.
8. Potrzebna jest polityka retencji audit logu i danych przed wdrożeniami komercyjnymi.

## Zasada fail-closed

Jeżeli serwer nie może bezpiecznie potwierdzić uprawnienia do operacji administracyjnej, operacja ma zostać odrzucona.

Niedostępność administracji jest bezpieczniejsza niż wykonanie uprzywilejowanej operacji na podstawie nieaktualnej sesji.

## Audit

Operacje wrażliwe powinny mieć ślad:

- actor user id / username,
- timestamp,
- action,
- object,
- details bez sekretów,
- przy korektach: reason i informacja pozwalająca ustalić co zmieniono.

Nigdy nie loguj:

- hasła,
- pełnego TOTP secret,
- session cookie,
- SECRET_KEY,
- DATABASE_URL z hasłem,
- tokenów uwierzytelniających.

## Rozwiązane w red-team (P4.5)

- HSTS header dodany (USE_HTTPS).
- SECRET_KEY wymagany w produkcji.
- RATELIMIT_STORAGE_URI z env (Redis).
- Lockout fail-closed na błędzie cache.
- MFA disable wymaga kodu TOTP.
- Walidacja inputów quick-fuel/maintenance/search.
- Open redirect przez referrer usunięty.
- XSS: import.html, osp-offline.js, app.js toast (textContent).
- M7: TEMPLATES_AUTO_RELOAD tylko w dev.

## Retencja i archiwizacja (P4.4)

- Audit log: retencja minimum 5 lat, potem archiwizacja do zimnego storage.
- Rekordy soft-deleted (wyjazdy, tankowania, serwis, sprzet): retencja 1 rok
  przed fizycznym usunieciem; przed usunieciem wymagany backup weryfikowany
  restorem.
- Backupy PostgreSQL: codziennie, retencja 30 dni, weryfikacja restore co kwartał.
- Sekrety i konfiguracja: backup poza repozytorium, szyfrowane.

## Security pass (P4.5)

Po P0-P3 wymagany nowy red-team audit (obecny RED_TEAM_AUDIT.md jest historyczny).
Zakres: autoryzacja, CSRF, offline queue, idempotencja, raporty, backup/restore,
zarzadzanie sesja, walidacja licznikow i sprzetu.

## Offline security

Offline jest wspieraną ścieżką, dlatego:

- każda mutacja ma client_mutation_id,
- retry jest idempotentny,
- 401/403 nie może kasować danych lokalnych,
- operacje są związane z użytkownikiem, który je utworzył,
- zmiana konta nie może automatycznie przejąć cudzej kolejki,
- UI jasno pokazuje status synchronizacji.

## Dane produkcyjne

Agent/developer:

- nie używa produkcyjnej bazy do testów,
- nie kopiuje danych osobowych do fixture bez anonimizacji,
- nie zapisuje .env/secrets w repo,
- nie wykonuje destrukcyjnej migracji bez backup/rollback planu.

## Przed produkcją

Wymagane:

- security pass bez otwartych CRITICAL/HIGH,
- test auth/admin revocation,
- test offline duplicate/retry/session-expiry,
- test backup + restore,
- HTTPS,
- rotacja produkcyjnych sekretów,
- osobne środowisko staging.
