# Changelog

Wszystkie istotne zmiany w projekcie OSP Logbook. Format oparty na
[Keep a Changelog](https://keepachangelog.com/pl/1.1.0/), wersjonowanie zgodne z
[Semantic Versioning](https://semver.org/lang/pl/).

## [Unreleased]

### Interfejs
- Import CSV (przegląd rundy po scaleniu): ponowienie potwierdzone paragonem czyści pamięć podręczną pulpitu; limit pliku CSV przy małym limicie żądania nie traci prawie całego miejsca na stałą rezerwę (produkcja bez zmian: 2 080 768 bajtów); odpowiedź 413 nie podaje limitu zapamiętanego przez stronę, tylko komunikat serwera albo prośbę o odświeżenie; wybrany plik zachowuje oczekujący klucz, nawet gdy zmienia się sposób liczenia odcisku; potwierdzone powtórzenie zostaje w pamięci strony, gdy magazyn ma rozliczoną wersję tego klucza lub inny oczekujący klucz; komunikat o nieznanym wyniku nie twierdzi, że sukces w innej karcie rozlicza tę próbę, jeśli klucz był inny; ostrzeżenie przed ponownym importem mówi, że pochodzi z zapisu w tej przeglądarce (po odtworzeniu bazy z kopii sprawdź listę tankowań, docs/DEPLOYMENT.md).
- Import CSV: odpowiedź 413 radzi odświeżyć stronę tylko wtedy, gdy w chwili odpowiedzi 413 klucz ponowienia jest nadal zapisany w `localStorage` (sprawdzane ponownie, nie tylko przy rozpoczęciu wysyłki); gdy jest tylko w pamięci strony, każe najpierw sprawdzić listę tankowań. Bez Web Locks (`navigator.locks`) komunikat o nieznanym wyniku nie obiecuje, że ponowne otwarcie strony odtworzy tę samą próbę (inna karta mogła zastąpić zapisany klucz), i każe najpierw sprawdzić listę tankowań.

- Naprawione szablony edycji tankowania, edycji wpisu serwisowego i importu CSV:
  zepsute znaczniki Jinja powodowały błąd 500 przy każdym otwarciu tych stron.
  Lista tankowań i lista serwisu mają teraz przycisk „Edytuj” (dla autora wpisu
  i administratora).
- Błędy HTTP (404, 403, 405, 400 i inne) w przeglądarce pokazują polską stronę
  błędu zamiast domyślnej angielskiej strony Werkzeuga; API bez zmian.
- Panel użytkowników: pole „Administrator” przy dodawaniu konta, oznaczenie roli
  i stanu 2FA, przycisk „Resetuj 2FA” (akcja istniała tylko w backendzie), brak
  przycisku usuwania własnego konta.
- Pojazdy: poprawiony układ listy (niedomknięte znaczniki), typ pojazdu przy
  edycji jest polem tekstowym z podpowiedziami, więc zapis nie kasuje typu spoza
  listy.
- Start: przyciski pojazdu nie wychodzą poza ekran telefonu; wskaźnik
  synchronizacji jest ukryty, gdy nic nie czeka w kolejce, i nie zasłania paska
  kart.
- Import CSV: strona wysyła klucz importu (osobny dla każdego wybranego pliku),
  więc ponowne wysłanie tego samego pliku po utracie odpowiedzi zwraca pierwszy
  wynik zamiast dodawać wpisy drugi raz (klucz jest zapisany w dzienniku
  zdarzeń w tej samej transakcji co wpisy, okno 7 dni). Przy nieznanym wyniku
  strona nie obiecuje „spróbuj ponownie”, tylko każe sprawdzić listę tankowań.
  Limit pliku pochodzi z konfiguracji (`MAX_CONTENT_LENGTH` minus narzut
  multipart), a odpowiedź 413 dla `/api/` jest w JSON, gdy zwraca ją Flask albo
  nginx ze skonfigurowanym `error_page 413 = @json413` (przykład w
  `etc/nginx/`); nginx bez tego bloku odrzuca zbyt duże żądanie przed Flaskiem
  stroną HTML 413, a strona importu traktuje każde 413 jako odrzucenie rozmiaru
  (nic nie zaimportowano), niezależnie od treści odpowiedzi. Uwaga dla integracji: w
  produkcji (żądanie max 2 MiB) limit samego pliku CSV to 2 080 768 bajtów
  (2 MiB minus 16 KiB), więc plik tuż poniżej 2 MiB, który wcześniej przechodził,
  dostanie teraz 400; opisane w OpenAPI i docs/DEPLOYMENT.md. Ponowienie z tym
  samym kluczem chroni przed duplikatami tylko w oknie 7 dni, a prawidłowy
  wynik wcześniej zatwierdzonego pliku ma pierwszeństwo przed bieżącą
  walidacją pojazdów. Klucz importu jest wiązany z kontem (identyfikator
  użytkownika w dzienniku zdarzeń), nie z nazwą użytkownika: następca konta o tej
  samej nazwie ani wpisy sprzed tej zmiany nie dostają cudzego wyniku. Strona
  importu rozpoznaje plik po SHA-256 jego zawartości (plik o tej samej nazwie,
  rozmiarze i dacie, ale innej treści dostaje nowy klucz). Gdy skrót nie jest
  dostępny (brak `crypto.subtle`, np. strona po HTTP, brak `File.arrayBuffer` albo
  błąd odczytu lub liczenia skrótu), plik jest rozpoznawany po nazwie, rozmiarze i
  dacie modyfikacji oraz tożsamości wybranego obiektu pliku: ten sam wybór
  (ponowne wysłanie bez ponownego wybierania) zachowuje klucz, a ponownie wybrany
  plik, nawet o tych samych metadanych, dostaje nowy klucz. Klucz oparty na
  metadanych jest trzymany tylko w pamięci strony, nigdy w `localStorage`, także gdy `localStorage` działa: po
  zamknięciu i ponownym otwarciu strony powstanie nowy klucz. Klucz oparty na
  skrócie zawartości trzyma pamięć strony, a dodatkowo `localStorage` (osobny wpis dla
  każdego konta i pliku, więc karty z różnymi plikami nie nadpisują sobie wpisów)
  na czas okna powtórzeń; ponowienie po ponownym otwarciu strony użyje go tylko
  wtedy, gdy `localStorage` działa (zablokowany lub pełny: ponowienie na tej samej
  stronie nadal używa klucza, po ponownym otwarciu powstanie nowy). Karta, która ma
  już własny nieostateczny klucz dla pliku, ponawia właśnie ten klucz i nie
  przejmuje klucza zapisanego później przez inną kartę; zapisany klucz przejmuje
  dopiero karta bez własnego (np. po ponownym otwarciu strony). Pamięć karty nigdy
  nie nadpisuje zapisanego wpisu, a ponawianie własnego klucza nie publikuje go
  z powrotem (pusty wpis może znaczyć, że inna karta potwierdziła import); do
  pamięci trwałej trafia tylko klucz nowej operacji. Przeterminowane wpisy nie są
  czyszczone przy ładowaniu strony: są ignorowane przy odczycie i nadpisywane, gdy
  ten sam plik jest importowany ponownie. Zapis i usuwanie wpisu w `localStorage` (publikacja nowego klucza i
  czyszczenie po odpowiedzi) wykonują się pod blokadą Web Locks (`navigator.locks`)
  nazwaną od konta i pliku, więc dwie karty z pustym wpisem kończą z jednym kluczem,
  a spóźniona odpowiedź nie usuwa klucza następcy. Bez `navigator.locks` (starsze
  przeglądarki) dwie karty, które jednocześnie widzą pusty wpis, mogą opublikować
  różne klucze i jedna nadpisze drugą: samym `localStorage` nie da się tego
  uczynić atomowym (to znane ograniczenie, nie naprawione), a serwer traktuje
  takie klucze jako osobne importy. Błąd bazy o nieznanym wyniku zapisu zwraca teraz HTTP 500 z JSON
  (`outcome: unknown`, `code: import_outcome_unknown`), nie 400 „Błąd odczytu pliku”;
  strona zachowuje klucz i każe sprawdzić, czy wpisy zapisano. Włączenie 2FA
  zapisuje się tylko dla dokładnie zweryfikowanego, oczekującego sekretu (reset
  przez administratora w międzyczasie unieważnia potwierdzenie). Bez trwałego
  odcisku (metadane) komunikat o nieznanym wyniku mówi, że ochrona ponowienia
  wymaga zachowania wyboru pliku i otwartej strony. Przed wycofaniem aplikacji do wersji bez
  kluczy importu wstrzymaj importy i uzgodnij niepewne (docs/DEPLOYMENT.md). Klucz rozlicza tylko odpowiedź trasy importu z
  wynikiem (`outcome`) i tylko dla dokładnie tego klucza, na który odpowiedziano
  (inny klucz tego samego pliku z innej karty zostaje); odmowy logowania, CSRF,
  limitu rozmiaru i limitu prób go nie rozliczają. Rozliczony wpis nie jest
  usuwany, tylko zamieniany na zapis „zaimportowano” (klucz, wynik, liczby, czas;
  wygasa z oknem 7 dni liczonym od utworzenia klucza, nie od sukcesu: sukces
  szóstego dnia zostawia potwierdzenie dostępne tylko do siódmego dnia): karta, która miała nieznany wynik tego samego importu i
  została ponownie otwarta, nie zaczyna po cichu nowego importu, tylko pyta
  (`confirm`), czy zaimportować plik jeszcze raz; to samo pytanie dostaje każdy
  ponowny import tego samego pliku w ciągu 7 dni. Ta gwarancja dotyczy tylko
  plików rozpoznanych po skrócie zawartości przy działającym `localStorage`:
  przy rozpoznawaniu po metadanych albo zablokowanym `localStorage` udany
  import może nie zostawić zapisu „zaimportowano”, więc powtórka może dostać nowy
  klucz i przejść bez pytania. Zapis powstaje tylko wtedy, gdy zaimportowano co
  najmniej jeden wpis (partia bez poprawnych wierszy nic nie zapisuje). Wynik
  bez zapisanych wierszy (`imported: 0`) nie tworzy zapisu „zaimportowano”, ale
  też nie usuwa oczekującego klucza: inna karta mogła w tym czasie zapisać ten
  sam plik pod tym samym kluczem, więc ponowienie użyje tego klucza (serwer
  odtworzy pokwitowanie, jeśli istnieje, albo przetworzy partię ponownie, jeśli
  nic nie zapisano). Dotyczy to także potwierdzonego powtórzenia: jego klucz
  zostaje oczekujący, a kolejna próba (także po ponownym otwarciu strony)
  używa tego samego klucza bez ponownego pytania; dopiero sukces z zapisanymi
  wierszami zamienia go na zapis „zaimportowano”. Jeśli zapisu
  „zaimportowano” nie da się zapisać w `localStorage` (albo plik jest
  rozpoznawany po metadanych), strona pamięta go w swojej pamięci i przy
  ponownym wyborze tego samego pliku na tej stronie pyta przed powtórzeniem.
  Wyjątek: gdy skrót zawartości jest niedostępny, ponowne wybranie tego samego
  pliku po udanym imporcie i wyczyszczeniu formularza tworzy nowy obiekt pliku
  o innej tożsamości, więc strona nie znajdzie zapisanego wyniku i nie zapyta.
  Zapisany w `localStorage` stan operacji ma pierwszeństwo przed wynikiem
  pamiętanym tylko w pamięci strony. Gdy `localStorage` jest nieczytelny od
  początku, potwierdzone powtórzenie wyniku pamiętanego tylko przez tę stronę
  jest wysyłane; gdy nieczytelny stał się wcześniej czytelny, współdzielony
  zapis, nic nie jest wysyłane. To samo dotyczy klucza, który był wcześniej
  zapisany w `localStorage` lub z niego przejęty, nawet jeśli pamięć stała się
  nieczytelna dopiero przy potwierdzeniu sukcesu: taki wynik nie jest traktowany
  jako prywatny dla strony. Strona zachowuje kopię zapisu „zaimportowano” także po jego
  trwałym zapisaniu, więc gdy `localStorage` stanie się nieczytelny później,
  ta sama karta nadal pyta przed powtórzeniem (potwierdzenie jest wtedy
  odrzucane, nic nie jest wysyłane); kopia wygasa z oknem 7 dni. Partia bez poprawnych wierszy bez klucza też
  zwraca `outcome: no_rows`.
  API: partia z kluczem `import_key` bez poprawnych wierszy sprawdza
  pokwitowanie jeszcze raz pod blokadą konta i klucza; jeśli inny request z tym
  kluczem zdążył zapisać partię, zwraca jego wynik (`replayed`). Jeśli
  pokwitowania nadal nie ma, odpowiedź ma `outcome: no_rows` zamiast
  `imported`: to wynik tylko tego żądania, a nie ustalony wynik klucza;
  strona pokazuje liczby i zachowuje klucz. Formularze edycji tankowania i
  wpisu serwisowego mają pole kosztu z `step="any"` (przy `min="0"`), więc
  wcześniej zapisane kwoty z większą liczbą miejsc po przecinku nie blokują
  edycji innych pól.
  Potwierdzenie ponownego importu obowiązuje tylko dla zapisu, który pokazano:
  jeśli w międzyczasie inna karta zmieniła stan albo `localStorage` stał się
  nieczytelny, nic nie jest wysyłane i trzeba wysłać plik jeszcze raz. Znane ograniczenie: ponownie otwarta karta przejmuje bieżący
  oczekujący klucz pliku; jeśli to klucz przerwanego, potwierdzonego powtórzenia,
  „odzyskanie” wykona to powtórzenie zamiast pokazać pierwotny wynik (pierwotne
  pokwitowanie nadal działa po swoim kluczu, ale karta nie wie, że to inna
  operacja). Wskazówka po nieznanym wyniku
  opiera się na tym, czy klucz faktycznie zapisano w `localStorage` (a nie tylko
  na działającym skrócie pliku) i mówi, że sukces w innej karcie oznacza zapisane
  wpisy. Blokada doradcza PostgreSQL jest teraz zawężona do konta i klucza (tak jak
  pokwitowanie), więc import innego konta z tym samym kluczem nie czeka na ten.
  Limit rozmiaru jest sprawdzany przy każdym żądaniu, więc po jego obniżeniu
  powtórka zatwierdzonego pliku może zostać odrzucona (bez duplikatów); zob.
  docs/DEPLOYMENT.md i OpenAPI.
- Użytkownicy: „Resetuj 2FA” jest powiązany z widzianą rejestracją 2FA (token
  HMAC, bez sekretu w HTML); nieaktualny formularz nie kasuje nowego faktora.
  Ten sam reset (z tokenem i blokadą wiersza) jest dostępny dla sekretu 2FA
  wydanego, ale niepotwierdzonego („Unieważnij sekret 2FA”).
- Sprzęt: nagłówki grupują po identyfikatorze pojazdu, nie po nazwie (wielkość
  liter i duplikaty nazw nie łączą pojazdów).
- Polskie znaki w etykietach i komunikatach, etykiety `for`/`id` w formularzach,
  linki powrotu, puste stany z ikonami, poprawne grupowanie listy sprzętu.

### Zmiany

- Minimalna długość hasła ustawianego w panelu administratora to 12 znaków
  (wcześniej 8); istniejące hasła pozostają ważne.
- Wyszukiwanie w widoku HTML i w `/api/search` używa wspólnego zapytania.
  JSON zwraca nadal tylko pola `type`, `id`, `date`, `vehicle`,
  `driver` i `description`; znaki `%` i `_` w zapytaniu są dopasowywane dosłownie.
- Migracja `20261208_0013` dodaje pięć indeksów trigramowych (GIN) dla
  wyszukiwania. Indeksy są budowane w jednej transakcji bez `CONCURRENTLY`, więc
  na czas budowy blokują zapisy do tabel `trips`, `fuel` i `maintenance`
  (dla bazy jednej jednostki OSP to sekundy). Cofnięcie usuwa te indeksy; samo
  przywrócenie starszego obrazu aplikacji ich nie usuwa, ale nie przeszkadzają
  one starszej wersji. Polecenie `alembic downgrade` uruchomione z katalogu
  głównego repozytorium nie działa (nie znajduje `backend/alembic.ini`, a plik
  ini zawiera tylko zastępczy URL bazy), dlatego użyj z katalogu głównego, przy
  ustawionym `DATABASE_URL` wdrożonej bazy (ta sama konfiguracja z `command.upgrade(cfg, 'head')`
  pozwala wykonać migrację ręcznie przed restartem usługi; na większej bazie warto
  tak zrobić, żeby budowa indeksów nie wydłużała startu workera Gunicorna
  ponad `--timeout`):

  ```bash
  python -c "import os; from alembic import command; from alembic.config import Config; cfg = Config('backend/alembic.ini'); cfg.set_main_option('sqlalchemy.url', os.environ['DATABASE_URL'].replace('%', '%%')); command.downgrade(cfg, '20261207_0012')"
  ```

### Poprawki

- Usunięcie wyjazdu przekierowuje tylko w obrębie tego samego originu
  (nagłówek `Referer` z obcego hosta jest ignorowany) i nie kończy się już
  błędem 500, gdy `Referer` jest nieprawidłowym adresem URL.
- Zapisy wyjazdów, tankowań i wpisów serwisowych unieważniają teraz także cache
  oznaczony tagiem `dashboard` (wcześniej czyszczony był tylko prefiks
  `dashboard:`, więc karty pojazdów mogły być nieaktualne). Tag jest czyszczony po
  usunięciu z cache ostatniego przebiegu pojazdu, więc awaria Redis przy tagach
  nie zostawia nieaktualnego przebiegu.
- Dodano blokadę wątków w fallbacku in-memory cache, aby równoległe żądania nie
  uszkodziły jego stanu.
- Uruchomienie `python app.py` używa tego samego limitera co trasy, więc limit
  prób logowania działa także przy bezpośrednim uruchomieniu.
- Usunięto przestarzały nagłówek `X-XSS-Protection`.
- `scripts/osp-health.sh` nie przerywa się, gdy któraś z usług jest nieaktywna.
- Specyfikacja OpenAPI jest zgodna z rzeczywistymi trasami i odpowiedziami:
  pola wymagane w schematach formularzy, odpowiedź 401 (wygasła sesja) przy
  operacjach GET, opis skąd wziąć token CSRF przed logowaniem, limit 2 MiB całego
  żądania importu CSV (odpowiedź 413), dokładniejszy opis przekierowania po
  logowaniu oraz brakujące wpisy `/api/session`, `/api/trips/active`
  i `/api/trips/{trip_id}/finish`. Test pilnuje, żeby żadna trasa `/api/` nie
  została pominięta.
- Zależności: `flask==3.1.3`, `werkzeug>=3.1.9`, `gunicorn>=27.0.1`,
  `redis>=8.2.0` i `qrcode>=8.2` w `pyproject.toml` i `requirements.txt`;
  CI sprawdza, że oba pliki są zgodne.
- Naprawiono import w `tests/conftest.py`, który przerywał zbieranie testów
  jednostkowych przed inicjalizacją `backend.db`.
- Testy integracyjne są pomijane, gdy środowisko testowe (Docker/testcontainers)
  jest niedostępne, zamiast przerywać cały przebieg testów.
- CI sprawdza także formatowanie (`ruff format --check`) i obejmuje `wsgi.py`.

### Wdrożenie

- Obraz Dockera bazuje na `python:3.12-slim-bookworm` (zgodnie z CI).
- Punktem wejścia Gunicorna jest teraz `wsgi:app` (`Dockerfile`, jednostka
  systemd, `docs/DEPLOYMENT.md`, `README.md`). Starsze `app:app` nadal działa
  dzięki leniwemu `__getattr__` w `app.py`.
- Moduł `wsgi` jest teraz częścią pakietu (`py-modules` w `pyproject.toml`), więc
  `gunicorn wsgi:app` działa także po instalacji z samego wheel.
- Utwardzono `etc/systemd/system/osp-logbook.service` dyrektywami sandboxingu
  (`ProtectSystem=strict`, `NoNewPrivileges=yes`, `PrivateTmp=yes`,
  `ProtectHome=yes`, `RestrictAddressFamilies`, puste
  `CapabilityBoundingSet=`/`AmbientCapabilities=`) z zapisem wyłącznie do
  `/run/osp-logbook` i `/var/log/osp-logbook`.
- `MemoryDenyWriteExecute=yes` w jednostce systemd jest zakomentowane. Dyrektywa
  blokuje pamięć jednocześnie zapisywalną i wykonywalną, której potrzebują
  closure libffi (Python `ctypes`/`cffi`). Obecne zależności nie zawierają
  `cffi`, `cryptography`, `argon2-cffi` ani `bcrypt`, ale nie sprawdzono tego na
  działającym hoście z systemd, więc dyrektywę można włączyć dopiero po
  potwierdzeniu, że usługa startuje i obsługuje żądania.
- Udokumentowano w `etc/nginx/sites-available/osp-logbook.conf`, że przykład
  wymaga terminacji TLS (certbot lub Cloudflare Tunnel) i gdzie ustawić
  `OSP_TRUST_PROXY=1`.
