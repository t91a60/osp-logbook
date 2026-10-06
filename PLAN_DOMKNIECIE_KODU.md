# PLAN_DOMKNIECIE_KODU.md — dokument archiwalny

Ten plik nie jest już aktywną roadmapą.

Poprzedni plan z sierpnia 2026 pomógł domknąć wiele usterek bezpieczeństwa, CI i jakości kodu, ale po analizie realnego procesu OSP Międzyrzecze priorytety produktu zostały zdefiniowane od nowa.

## Aktualne źródła prawdy

1. PRODUCT_SCOPE.md — co budujemy i dlaczego.
2. AGENTS.md — jak agent ma pracować i czego nie robić.
3. HERMES_PLAN.md — aktualna kolejność implementacji do production-ready.
4. SECURITY.md — aktualne wymagania bezpieczeństwa.
5. RED_TEAM_AUDIT.md — historyczny audyt; używać jako materiał referencyjny, nie jako bieżący backlog.

## Co zostało już domknięte wcześniej

Historycznie wykonano m.in.:
- CI z Ruff/Pyright/pytest,
- coverage >= 85%,
- Docker build,
- CSRF i rotację tokenu,
- CSP bez unsafe-inline dla stylów,
- MFA/TOTP,
- lockout,
- poprawki optimistic UI,
- część problemów offline,
- soft-delete wpisów głównych,
- walidację odo_end >= odo_start,
- poprawki puli połączeń i audit service.

Nie implementuj tych punktów ponownie bez wykrycia konkretnej regresji w aktualnym kodzie.

## Dlaczego plan został zastąpiony

Nowa analiza wykazała ważniejsze problemy domenowe:
- jeden fizyczny wyjazd nie jest jeszcze modelowany jako jeden rekord ACTIVE -> COMPLETED,
- Quick Trip nie wymaga licznika startowego,
- istnieją dwie kolejki offline,
- brak pełnej idempotency dla mutacji offline,
- sprzęt i minuty pracy nie są częścią raportu,
- kasowanie/edycja inventory może zagrozić historycznej prawdzie,
- finalny raport dla PSP Tychy wymaga odwzorowania faktycznie używanego wzoru.

Dlatego dalsza praca odbywa się wyłącznie według HERMES_PLAN.md.
