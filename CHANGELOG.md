# Changelog

Wszystkie istotne zmiany w projekcie OSP Logbook. Format oparty na
[Keep a Changelog](https://keepachangelog.com/pl/1.1.0/), wersjonowanie zgodne z
[Semantic Versioning](https://semver.org/lang/pl/).

## [Unreleased]

### Poprawki

- Naprawiono import w `tests/conftest.py`, który przerywał zbieranie testów
  jednostkowych przed inicjalizacją `backend.db`.
- Testy integracyjne są pomijane, gdy środowisko testowe (Docker/testcontainers)
  jest niedostępne, zamiast przerywać cały przebieg testów.
- Naprawiono inwalidację cache opartą na tagach: unieważnienie tagu usuwa teraz
  także powiązane z nim klucze.
- Dodano blokadę wątków w fallbacku in-memory cache, aby równoległe żądania nie
  uszkodziły jego stanu.
- Wyrównano kontrakt OpenAPI z rzeczywistymi ścieżkami i odpowiedziami API.
- Poprawiono nagłówki bezpieczeństwa, zachowanie przekierowań oraz endpoint
  `/health`.

### Wdrożenie

- Utwardzono `etc/systemd/system/osp-logbook.service` dyrektywami sandboxingu
  (`ProtectSystem=strict`, `NoNewPrivileges=yes`, `PrivateTmp=yes`,
  `ProtectHome=yes`, puste `CapabilityBoundingSet=`/`AmbientCapabilities=`,
  `MemoryDenyWriteExecute=yes`) z zapisem wyłącznie do
  `/run/osp-logbook` i `/var/log/osp-logbook`.
- Udokumentowano w `etc/nginx/sites-available/osp-logbook.conf`, że przykład
  wymaga terminacji TLS (certbot lub Cloudflare Tunnel) i gdzie ustawić
  `OSP_TRUST_PROXY=1`.
