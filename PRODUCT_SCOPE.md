# Zakres produktu: OSP Logbook

## Status

Dokument nadrzędny dla zakresu produktu przed pilotażem w OSP Międzyrzecze.

Jeżeli pomysł funkcji nie wspiera ewidencji pojazdów, sprzętu, tankowań, serwisu, raportowania, bezpieczeństwa albo niezawodności tego procesu, domyślnie nie należy go implementować.

## Spis treści

- [1. Użytkownik i środowisko](#1-użytkownik-i-środowisko)
- [2. Problem, który rozwiązujemy](#2-problem-który-rozwiązujemy)
- [3. Główny scenariusz: wyjazd](#3-główny-scenariusz-wyjazd)
- [4. Korekta danych](#4-korekta-danych)
- [5. Sprzęt](#5-sprzęt)
- [6. Pojazdy](#6-pojazdy)
- [7. Offline](#7-offline)
- [8. Raporty](#8-raporty)
- [9. Tankowania i serwis](#9-tankowania-i-serwis)
- [10. Role](#10-role)
- [11. Dostępność i prostota](#11-dostępność-i-prostota)
- [12. Bezpieczeństwo i prywatność](#12-bezpieczeństwo-i-prywatność)
- [13. Model przyszłej sprzedaży](#13-model-przyszłej-sprzedaży)
- [14. Poza zakresem](#14-poza-zakresem)
- [15. Kryterium pilotażu](#15-kryterium-pilotażu)

## 1. Użytkownik i środowisko

Pierwszym i referencyjnym wdrożeniem jest OSP Międzyrzecze.

Aplikacja jest używana głównie przez strażaków/kierowców na telefonie, często szybko, czasem przy słabym lub zerowym zasięgu. Administrator zarządza użytkownikami, pojazdami, sprzętem, korektami i raportami.

Aktualne dane jednostki obejmują dwa pojazdy określane roboczo jako Fiat i Ducato. Te nazwy są danymi wdrożenia, nie logiką aplikacji.

## 2. Problem, który rozwiązujemy

Przy każdym wyjeździe trzeba zarejestrować informacje potrzebne do ewidencji i późniejszych zestawień, przede wszystkim:
- pojazd,
- kierowcę,
- datę i czas,
- stan licznika przy wyjeździe,
- stan licznika po powrocie,
- cel/trasa/uwagi,
- użycie sprzętu oraz czas pracy sprzętu tam, gdzie jest rozliczany,
- tankowania i serwis.

OSP Logbook ma zastąpić lub maksymalnie uprościć ręczne przepisywanie tych danych.

## 3. Główny scenariusz: wyjazd

### Rozpoczęcie

Strażak wybiera „Rozpocznij wyjazd”.

Wymagane:
- pojazd,
- kierowca,
- licznik startowy,
- cel wyjazdu,
- data/czas startu.

System:
- podpowiada ostatni znany licznik,
- ostrzega przy podejrzanym odczycie,
- tworzy jeden wyjazd w stanie ACTIVE,
- działa tak samo logicznie online i offline.

### W trakcie

Na ekranie głównym widoczny jest aktywny wyjazd:
- pojazd,
- kierowca,
- czas od startu,
- cel,
- status synchronizacji.

### Powrót

Strażak wybiera „Zakończ wyjazd”.

Wymagane:
- licznik końcowy,
- czas powrotu.

Opcjonalne, zależnie od zdarzenia:
- użyty sprzęt,
- ilość,
- czas pracy sprzętu,
- uwagi.

System aktualizuje **ten sam** wyjazd do stanu COMPLETED i wylicza przebieg.

## 4. Korekta danych

Błąd człowieka jest normalnym przypadkiem.

Korekta:
- nie może niszczyć poprzedniej informacji bez śladu,
- wymaga autoryzacji,
- zapisuje, kto, kiedy i co zmienił,
- dla istotnych pól może wymagać powodu korekty.

Nie projektujemy historii tak, aby użytkownik mógł „wyczyścić” fakt istnienia wyjazdu.

## 5. Sprzęt

Sprzęt należy do pojazdu.

Każda pozycja sprzętu powinna docelowo mieć m.in.:
- nazwę,
- kategorię,
- ilość,
- jednostkę,
- aktywny/wycofany,
- czy ewidencjonujemy czas pracy.

Przy wyjeździe:
- można wybrać tylko sprzęt z wybranego pojazdu,
- dla sprzętu z ewidencją czasu podaje się minuty,
- dla pozostałego wystarczy użycie/ilość,
- historyczny wpis zachowuje prawdziwą nazwę/parametry z czasu zdarzenia.

Wycofanie sprzętu nie usuwa historii.

## 6. Pojazdy

Pojazd ma własną historię:
- wyjazdów,
- liczników,
- tankowań,
- serwisu,
- sprzętu.

Pojazd z historią powinien być wycofywany/dezaktywowany, a nie fizycznie kasowany.

Projekt nie może zakładać dokładnie dwóch pojazdów. OSP Międzyrzecze ma obecnie dwa, ale inne wdrożenia mogą mieć inną liczbę.

## 7. Offline

Offline jest częścią produktu, a nie awaryjnym dodatkiem.

Użytkownik może rozpocząć i zakończyć wyjazd oraz zapisać inne wspierane operacje bez internetu.

Wymagania:
- jedna kolejka operacji,
- trwałe przechowywanie lokalne,
- idempotency UUID,
- retry po odzyskaniu internetu,
- ręczny fallback synchronizacji dla przeglądarek bez Background Sync,
- brak utraty danych po wygaśnięciu sesji,
- ochrona przed przypisaniem cudzej operacji po zmianie użytkownika,
- czytelny licznik operacji oczekujących,
- historia ostatniej synchronizacji.

Preferowany stan UI:
- Online — wszystko zsynchronizowane.
- Offline — N zmian czeka.
- Synchronizowanie — X/N.
- Błąd — N zmian wymaga uwagi.

## 8. Raporty

Raport jest funkcją podstawową.

Musi dać się wygenerować dla:
- okresu,
- konkretnego pojazdu,
- wszystkich pojazdów, jeżeli ma to sens.

Warstwa raportowa musi korzystać z jednej logiki/repozytorium; nie utrzymujemy równoległych zapytań SQL w route i repository.

Raport pojazdu obejmuje:
- datę,
- czas start/powrót,
- kierowcę,
- cel,
- odo_start,
- odo_end,
- km,
- uwagi.

Raport sprzętu obejmuje:
- zdarzenie/wyjazd,
- sprzęt,
- ilość,
- minuty pracy, jeśli dotyczy.

Docelowy eksport powinien być możliwy do wydruku/PDF. Dokładny formularz dla PSP Tychy zostanie zamrożony po dostarczeniu aktualnego wzoru używanego przez jednostkę.

## 9. Tankowania i serwis

Pozostają częścią zakresu, ale nie mogą odciągać pracy od podstawowego przepływu wyjazdu.

Tankowanie:
- pojazd,
- data,
- kierowca,
- licznik,
- litry,
- koszt opcjonalny/zgodny z wymaganiami jednostki,
- uwagi.

Serwis:
- pojazd,
- data,
- licznik,
- opis,
- koszt,
- status,
- priorytet,
- termin.

Przypomnienia serwisowe są wartościowe dopiero po domknięciu P0.

## 10. Role

Minimum:
- użytkownik/strażak,
- administrator.

Nie rozbudowuj RBAC, dopóki realne wdrożenie nie pokaże potrzeby kolejnych ról.

Administrator:
- zarządza użytkownikami,
- zarządza pojazdami i sprzętem,
- wykonuje korekty,
- generuje raporty,
- widzi audyt.

## 11. Dostępność i prostota

Interfejs ma być zrozumiały bez szkolenia technicznego.

Wymagania:
- mobile-first,
- duże elementy dotykowe,
- minimum wpisywania ręcznego,
- czytelne etykiety zamiast technicznych nazw,
- brak krytycznych funkcji ukrytych tylko w gestach,
- poprawny focus,
- sensowne aria labels,
- zoom strony nie może być blokowany,
- formularz nie może zgubić wpisanych danych przy chwilowym problemie z siecią.

## 12. Bezpieczeństwo i prywatność

Przechowujemy dane osobowe i dane operacyjne jednostki.

Wymagane:
- TLS,
- silne sekrety,
- bezpieczne cookies,
- CSRF,
- rate limiting,
- TOTP/MFA,
- lockout,
- audit log,
- backup i test odtwarzania,
- minimalizacja danych,
- procedura retencji przed komercyjnym wdrożeniem.

Uprzywilejowane operacje są fail-closed.

## 13. Model przyszłej sprzedaży

Pierwszy cel: stabilna produkcja w OSP Międzyrzecze.

Później:
- jedna baza kodu,
- konfiguracja jednostki,
- osobna instancja aplikacji per OSP,
- osobna baza danych per OSP,
- osobne backupy/secrets per OSP.

Nie budujemy teraz współdzielonego multi-tenant SaaS.

Dane jednostki, pojazdy, kategorie, sprzęt i szablony nie powinny być hardkodowane w logice aplikacji. OSP Międzyrzecze może mieć własny seed/onboarding profile.

## 14. Poza zakresem

Bez nowej decyzji nie budujemy:
- Discorda,
- chatbota,
- AI w produkcie,
- dyspozytorni,
- ewidencji całej działalności OSP,
- rozbudowanego HR/kadr,
- CRM,
- ERP,
- komunikatora,
- mapowania akcji live,
- mikroserwisów,
- Kubernetes,
- GraphQL,
- wspólnej bazy dla wielu jednostek.

## 15. Kryterium pilotażu

Pilot w OSP Międzyrzecze może wystartować dopiero, gdy:
- jeden wyjazd jest jednym rekordem ACTIVE -> COMPLETED,
- licznik start i koniec są integralną częścią przepływu,
- sprzęt jest poprawnie przypisany i raportowany,
- offline nie gubi ani nie dubluje operacji,
- użytkownik widzi stan synchronizacji,
- autoryzacja krytycznych operacji jest fail-closed,
- backup i restore są przetestowane,
- główne scenariusze działają na iOS Safari i Android Chrome,
- raport miesięczny nie wymaga ręcznego przepisywania danych z aplikacji.

## Powiązane dokumenty

- [README](README.md): przegląd projektu i uruchomienie lokalne
- [Audyt pilotażowy](docs/AUDYT_PILOTAZOWY.md): ustalenia i lista odbiorowa
- [Bezpieczeństwo](SECURITY.md): zabezpieczenia aplikacji
