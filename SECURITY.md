# Bezpieczeństwo OSP Logbook

System przechowuje dane osobowe użytkowników i dane operacyjne OSP. Wynik
audytu kodu nie zastępuje odbioru wdrożenia ani uzgodnień z administratorem
danych. Rozdziel jednostki na osobne instancje.

## Zgłaszanie usterek

Problemy bezpieczeństwa zgłaszaj prywatnie właścicielowi projektu. Opisz wpływ
i dotkniętą wersję, bez danych produkcyjnych, haseł i tokenów. Nie wykonuj
testów destrukcyjnych na danych jednostki.

## Zabezpieczenia aplikacji

- **Sesja i MFA**: hasła haszowane, ciasteczka `HttpOnly` i `SameSite=Lax`,
  w produkcji `Secure` i HSTS. TOTP, ograniczenie prób logowania i świeży
  odczyt uprawnień administracyjnych z bazy. Błąd odczytu nie nadaje uprawnień.
- **Mutacje i CSRF**: token sesji nie zmienia się po każdym zapisie. Jest
  powiązany z sesją i odświeżany przy zalogowaniu. Przed wysłaniem kolejka
  sprawdza aktualnego użytkownika i pobiera jego token. Serwer ponownie
  sprawdza deklarowane konto oraz niezależnie uprawnienia do operacji.
- **Dane lokalne**: service worker przechowuje tylko wskazane publiczne pliki,
  a nie prywatny HTML czy API. Przeglądarka przechowuje lokalne szkice oraz
  niewysłane wyjazdy. Podział po koncie ogranicza ich widoczność w aplikacji,
  ale nie szyfruje danych na urządzeniu. Używaj blokady ekranu i osobnych
  profili przeglądarki na współdzielonym sprzęcie.
- **Kolejka**: dotyczy wyjazdów, nie tankowań i serwisu. Wygaśnięcie sesji
  nie usuwa niewysłanego wpisu. Sprzeczne i odrzucone wpisy wymagają
  uzgodnienia. Starsze kolejki o niepewnym właścicielu nie są wysyłane.

## Zasady operacyjne

- **Logi**: nie zapisuj haseł, sekretów TOTP, ciasteczek, tokenów ani DSN
  z hasłami. Zapisuj sprawcę, czas, działanie i powód istotnych korekt tam,
  gdzie wymaga tego proces jednostki.
- **Dane i retencja**: nie kopiuj danych jednostki do testów bez anonimizacji.
  Ustal retencję logów, kont, ewidencji i kopii z osobą odpowiedzialną za dane.
  Retencja plików kopii nie oznacza automatycznej retencji danych aplikacji.
- **Odbiór**: potwierdź HTTPS, granicę zaufania proxy, uprawnienia kont,
  scenariusze bez sieci i odzyskanie kopii na docelowej infrastrukturze.
  Szczegóły w [instrukcji wdrożenia](docs/DEPLOYMENT.md) i
  [audycie pilotażowym](docs/AUDYT_PILOTAZOWY.md).
