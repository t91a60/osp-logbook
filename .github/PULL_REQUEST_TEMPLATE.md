## Opis

<!-- Co zmienia ten pull request i dlaczego? -->

## Rodzaj zmiany

- [ ] Poprawka błędu
- [ ] Nowa funkcja
- [ ] Dokumentacja
- [ ] Baza danych / migracja
- [ ] Build / CI

## Jak to sprawdzono

<!-- Polecenia, testy, środowisko. -->

## Lista kontrolna

- [ ] Zachowanie jest zgodne z [PRODUCT_SCOPE.md](https://github.com/t91a60/osp-logbook/blob/HEAD/PRODUCT_SCOPE.md).
- [ ] `ruff check backend tests app.py run.py wsgi.py`, `ruff format --check backend tests app.py run.py wsgi.py`, `pyright` i `pytest tests/ -q` przechodzą lokalnie.
- [ ] Dla zmian w bazie, repozytoriach, trybie offline lub raportach uruchomiono testy integracyjne.
- [ ] Zmiana schematu ma migrację Alembic, a `schema.sql` jest zaktualizowany razem z nią.
- [ ] Brak regresji w historii danych (wyjazdy, liczniki, sprzęt, korekty).
- [ ] Dokumentacja jest zaktualizowana, jeśli zmienił się kontrakt produktu lub API.
- [ ] Pull request nie zawiera sekretów, haseł ani danych jednostki.
