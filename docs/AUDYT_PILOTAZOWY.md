# Audyt pilotażowy OSP Logbook

> **Rekomendacja: zacznij od stagingu, następnie od jednej jednostki z równoległą
> ewidencją.** To przegląd i poprawki w przekazanym kodzie. Nie obejmuje audytu
> docelowego hostingu, formalnej oceny ochrony danych ani odbioru przez jednostkę.

## Najważniejsze ustalenia i poprawki

| Priorytet | Ustalenie | Zmiana |
| --- | --- | --- |
| P0 | Dane prywatne mogły pozostać w pamięci podręcznej przeglądarki zarządzanej przez service worker. Kolejka ze starszej wersji nie dawała pewności, do kogo należy zapis. | Service worker buforuje tylko publiczne pliki z listy. Prywatny HTML i API mają `no-store`. Kolejka i szkice są rozdzielone po koncie, a serwer sprawdza konto przy zapisie. Stare wpisy nie są wysyłane automatycznie. |
| P0 | Ponowienie zakończenia wyjazdu po utracie odpowiedzi mogło dać błędne potwierdzenie. | Zakończenie aktualizuje ten sam rekord w transakcji ze sprzętem. Powtórzenie identycznego zapisu tym samym identyfikatorem nie tworzy duplikatu. Konflikt danych nie jest potwierdzany jako sukces. Migracja `20261121_0011` dodaje odcisk zapisu zakończenia. |
| P1 | Interfejs powrotu nie zawsze pokazywał dodawanie sprzętu; otwarte wyjazdy zaburzały raport. | Naprawiono formularz i zapis ilości oraz czasu pracy. Nieprawidłowy sprzęt blokuje zapis zamiast znikać po cichu. Raport odczytuje dane z bazy i wyklucza aktywne wyjazdy. |
| P1 | W ustawieniach MFA można było ponownie wyświetlić aktywny sekret; uruchomienie produkcyjne nie zawsze wymuszało te same ustawienia. | Aktywny TOTP nie jest ponownie ujawniany. Wyłączenie MFA używa pola kodu. Tryb produkcyjny wymaga odpowiedniej konfiguracji sekretów i Redis; zaufanie nagłówkom proxy jest opcjonalne. |
| P1 | Obraz pomijał migracje, a równoległy start mógł je wykonać jednocześnie. Brakowało sprawdzonej procedury powrotu z kopii. | Poprawiono kontekst obrazu i instalację z paczek przygotowanych podczas budowania. Migracje chroni blokada PostgreSQL. Skrypty tworzą kopię z sumą SHA-256 i odtwarzają transakcyjnie do osobnej, pustej bazy. |

## Weryfikacja

- **Automatyzacja**: 712 testów Python na PostgreSQL 17.12 i Redis 7.4.12;
  pokrycie instrukcji `backend` 86,48% przy progu 85%. Przeszło też 6 testów
  JavaScript oraz kontrole Ruff i Pyright. Pytest zgłosił cztery ostrzeżenia.
  Regresje obejmują m.in. konflikt zapisu, zmianę konta, wygaśnięcie sesji,
  sprzęt, raport i rzeczywiste wykonanie skryptów kopii i odtwarzania.
- **Kontener**: zbudowano go lokalnie po dostarczeniu zaufanego CA środowiska
  testowego na etapie pobierania paczek. Na pustej bazie Gunicorn uruchomił
  dwa workery jako użytkownik bez uprawnień roota; `/health` zwrócił 200,
  baza osiągnęła rewizję `20261121_0011` i powstało jedno konto administratora.
  To lokalny test, nie uruchomienie GitHub Actions ani wdrożenie.
- **Chromium**: na danych fikcyjnych rozpoczęto wyjazd, otwarto formularz
  powrotu i zapisano go bez sieci. Po odzyskaniu łączności kolejka się
  opróżniła; w bazie był jeden zakończony wyjazd, licznik 100 → 110 oraz
  jedna pompa z 15 minutami pracy.
- **Granice testu**: symulacja w Chromium nie zastępuje próby na fizycznych
  telefonach. Nie weryfikuje też certyfikatu, konfiguracji proxy ani kopii
  na infrastrukturze jednostki.

## Co nadal wymaga uwagi

- **Offline**: wypełniony, otwarty formularz wyjazdu może zapisać oczekujący
  wpis. Bez sieci nie otworzysz prywatnej strony od zera. Start musi dotrzeć
  do serwera, zanim będzie można zakończyć wyjazd. Paliwo i serwis nie są
  wysyłane z kolejki. Niewysłany wpis może przepaść po skasowaniu pamięci
  przeglądarki lub utracie telefonu. Wspólny profil przeglądarki nie jest
  bezpiecznym sposobem rozdzielania lokalnych danych.
- **Rozbieżności**: wpis odrzucony lub zapisany w starej kolejce wymaga
  ręcznego porównania z serwerem i ewidencją awaryjną. Nie czyść danych
  przeglądarki, dopóki nie uzgodnisz niewysłanych zapisów.
- **Proces jednostki**: sprawdź wymagany format raportów, granicę miesiąca,
  wyjazd przez północ, zmianę pojazdu lub kierowcy i zasady korekt. Uzgodnij
  retencję danych, dostęp do raportów, właściciela alertów i sposób odbierania
  uprawnień. Testy nie stanowią potwierdzenia zgodności operacyjnej ani prawnej.

## Lista odbiorowa przed pierwszą jednostką

- [ ] Na stagingu przejdź [instrukcję wdrożenia](DEPLOYMENT.md) od pustej bazy
  i od odtworzonej kopii. Zweryfikuj HTTPS, ponowny start po usunięciu hasła
  bootstrap i osobne konta z uprawnieniami.
- [ ] Na Androidzie z Chrome i iPhonie z Safari sprawdź formularz w PWA:
  utratę sieci, utratę odpowiedzi po zapisie, ponowne otwarcie aplikacji,
  wygaśnięcie sesji, przełączenie kont i ręczne rozliczenie odrzuconego wpisu.
- [ ] Odzyskaj zaszyfrowaną kopię z niezależnej lokalizacji, odtwórz ją
  do osobnej bazy i porównaj przykładowe raporty. Zmierz czas odtworzenia
  i ustal akceptowalną utratę ostatnich wpisów przy awarii.
- [ ] Przeszkol jedną jednostkę. Prowadź dotychczasową ewidencję równolegle
  i codziennie sprawdzaj niesynchronizowane wpisy oraz rozbieżności.
- [ ] Nie rozszerzaj pilotażu i nie zastępuj starej ewidencji, jeśli zniknął
  wpis, pojawił się duplikat, dane pomieszały się między kontami, raport
  nie zgadza się z ewidencją albo odtworzenie nie mieści się w ustalonym czasie.

## Powiązane dokumenty

- [Status projektu](STATUS.md)
- [Instrukcja wdrożenia](DEPLOYMENT.md)
- [Bezpieczeństwo](../SECURITY.md)
