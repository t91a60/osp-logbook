# Notatka licencyjna (F0.4, zaktualizowana 2026-08-30)

**Stan:** decyzja podjęta — **MIT** (decyzja właściciela, powiązana z F6.2 planu).

- `LICENSE` = **MIT License, Copyright (c) 2026 Nikodem** (plik w repo, wersjonowany).
- `pyproject.toml`: `license = {text = "MIT"}` (zgodny ze stanem pliku `LICENSE` i czytelnym
  `README.md` → sekcja License).
- Model handlowy przy MIT: wolne rozpowszechnianie kodu, sprzedaż „wdrożenie + utrzymanie + hosting"
  oraz ewentualna płatna umowa licencyjna per-OSP zgodna z MIT — do ustalenia w F6.3 (umowa
  wdrożeniowa, SLA/odpowiedzialność). MIT = brak gwarancji; zakres odpowiedzialności wyłącznie
  w umowie wdrożeniowej.
- **BOM zależności:** lista pakietów wraz z wersjami i licencjami zewnętrznych bibliotek powinna
  zostać wygenerowana w momencie wydania (np. `pip-licenses`), ze szczególnym uwzględnieniem
  licencji kopyleft (GPL/AGPL), które wymagają rozszerzenia ich warunków na kod aplikacji.
- Pozostaje do uzgodnienia przed wdrożeniem komercyjnym (F6.1, F6.3–F6.5):
  (1) RODO — treść umowy powierzenia przetwarzania (DPA) z klientem-OSP,
  (2) wzór umowy wdrożeniowej + SLA,
  (3) kontakt + polityka odpowiedzialnego zgłaszania luk w `SECURITY.md`.