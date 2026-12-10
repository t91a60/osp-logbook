# Changelog

Wszystkie istotne zmiany w projekcie OSP Logbook. Format oparty na
[Keep a Changelog](https://keepachangelog.com/pl/1.1.0/), wersjonowanie zgodne z
[Semantic Versioning](https://semver.org/lang/pl/).

## [Unreleased]

### Zmiany

- Minimalna długość hasła ustawianego w panelu administratora to 12 znaków
  (wcześniej 8); istniejące hasła pozostają ważne.
- Wyszukiwanie w widoku HTML i w `/api/search` używa wspólnego zapytania.
  JSON zwraca nadal tylko pola `type`, `id`, `date`, `vehicle`,
  `driver` i `description`; znaki `%` i `_` w zapytaniu są dopasowywane dosłownie.
- Migracja `20261208_0013` dodaje pięć indeksów trigramowych (GIN) dla
  wyszukiwania. Indeksy są budowane w jednej transakcji bez `CONCURRENTLY`, więc
  na czas budowy blokują zapisy do tabel `trips`, `fuel` i `maintenance`
  (dla bazy jednej jednostki OSP to sekundy). Cofnięcie: `alembic downgrade
  20261207_0012` usuwa te indeksy; samo przywrócenie starszego obrazu aplikacji
  ich nie usuwa, ale nie przeszkadzają one starszej wersji.

### Poprawki

- Usunięcie wyjazdu nie kończy się już błędem 500, gdy nagłówek `Referer` jest
  nieprawidłowym adresem URL; następuje bezpieczne przekierowanie na listę.
- Unieważnienie tagu `dashboard` wykonywane jest po usunięciu wpisu z cache
  ostatniego przebiegu pojazdu, więc awaria Redis przy tagach nie zostawia
  nieaktualnego przebiegu.
- Specyfikacja OpenAPI: dodano odpowiedź 401 (wygasła sesja) przy operacjach GET,
  opis skąd wziąć token CSRF przed logowaniem, limit 2 MiB całego żądania importu
  CSV (odpowiedź 413) i dokładniejszy opis przekierowania po logowaniu.
- Zależności: przywrócono dolne granice `gunicorn>=27.0.1`, `redis>=8.2.0`
  i `qrcode>=8.2` w `pyproject.toml` i `requirements.txt`.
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
