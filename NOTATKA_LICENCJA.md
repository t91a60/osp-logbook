# Notatka licencyjna (F0.4)

**Stan:** decyzja robocza — do aktualizacji przed publiczną dystrybucją.

- Projekt jest oznaczony jako **Proprietary** (`pyproject.toml`, `license = {text = "Proprietary"}`).
- Brak pliku `LICENSE`: do czasu decyzji właściciela nie dodajemy pliku licencji, aby uniknąć
  przypadkowego udzielenia szerszych praw niż zamierzono.
- **BOM zależności:** lista pakietów wraz z wersjami i licencjami zewnętrznych bibliotek powinna
  zostać wygenerowana w momencie wydania (np. `pip-licenses`), ze szczególnym uwzględnieniem
  licencji kopyleft (GPL/AGPL), które wymagają rozszerzenia ich warunków na kod aplikacji.
- Zalecenie: przed pierwszym publicznym udostępnieniem uzgodnić (1) typ licencji dla kodu,
  (2) postanowienia dla danych użytkowników/strażaków (RODO — powiązane z F6),
  (3) proces zgłaszania luk bezpieczeństwa.