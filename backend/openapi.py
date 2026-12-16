"""OpenAPI 3.0 specification for the OSP Logbook REST API.

Served as JSON at ``/api/openapi.json``. The document covers the JSON
endpoints consumed by the PWA (`backend/routes/api.py`) plus the health
check. HTML pages are session-based and left out of the API surface.

The write handlers read ``request.form`` / ``request.files``, so request
bodies are form encoded: ``application/x-www-form-urlencoded`` for plain
HTML forms and ``multipart/form-data`` for the ``FormData`` posts made by
the PWA. Every mutating request must also carry the session CSRF token in
the ``X-CSRFToken`` header (or, for form posts, the ``_csrf_token``
field); see `backend/web/app_setup.py`.
"""

from __future__ import annotations

from typing import Any

VERSION = "3.0.3"

# Content types the forms accept: HTML forms and browser FormData posts.
FORM_CONTENT_TYPES = ("application/x-www-form-urlencoded", "multipart/form-data")


def _form_body(
    fields: dict[str, Any],
    description: str,
    *,
    required: bool = True,
    required_fields: list[str] | None = None,
    required_any_of: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Describe a form request body accepted by ``request.form``."""
    schema: dict[str, Any] = {"type": "object", "properties": fields}
    if required_fields:
        schema["required"] = required_fields
    if required_any_of:
        # Alternative field combinations where at least one must be present,
        # e.g. a value sent as ``purpose`` or as ``purpose_select``.
        schema["anyOf"] = required_any_of
    return {
        "required": required,
        "description": description,
        "content": {content_type: {"schema": schema} for content_type in FORM_CONTENT_TYPES},
    }


def _form_body_alternatives(
    description: str,
    alternatives: list[dict[str, Any]],
) -> dict[str, Any]:
    """Describe a form body that is valid when any one alternative matches."""
    return {
        "required": True,
        "description": description,
        "content": {
            content_type: {"schema": {"anyOf": alternatives}} for content_type in FORM_CONTENT_TYPES
        },
    }


def _csrf_header() -> dict[str, Any]:
    """CSRF token, sent either as a header or in the ``_csrf_token`` form field.

    ``csrf_protect`` accepts the header on any mutating request and, for form
    posts, the ``_csrf_token`` field; the header itself is therefore optional.
    """
    return {
        "name": "X-CSRFToken",
        "in": "header",
        "required": False,
        "description": (
            "Token CSRF sesji z `/api/session` (wymaga zalogowania; przed "
            "logowaniem token jest w ukrytym polu `_csrf_token` formularza "
            "`GET /login`, razem z ciasteczkiem sesji). Nagłówek jest "
            "opcjonalny: formularze mogą zamiast niego wysłać pole "
            "`_csrf_token`. Bez któregokolwiek z nich mutujące żądanie kończy "
            "się 403."
        ),
        "schema": {"type": "string"},
    }


def _string_fields(names: list[str]) -> dict[str, Any]:
    """Form fields: HTML form values always arrive as strings."""
    return {name: {"type": "string"} for name in names}


_TRIP_FIELDS = _string_fields(
    [
        "vehicle_id",
        "date",
        "driver",
        "purpose_select",
        "purpose_custom",
        "purpose",
        "notes",
        "odo_start",
        "odo_end",
        "time_start",
        "time_end",
        "trip_mode",
        "client_mutation_id",
        "_client_mutation_id",
    ]
)
# Equipment rows are repeated form fields (parallel arrays), not scalars.
_TRIP_FIELDS.update(
    {
        "eq_id[]": {"type": "array", "items": {"type": "string"}},
        "eq_qty[]": {"type": "array", "items": {"type": "string"}},
        "eq_min[]": {"type": "array", "items": {"type": "string"}},
    }
)
_FINISH_TRIP_FIELDS = _string_fields(
    ["odo_end", "time_end", "notes", "client_mutation_id", "_client_mutation_id"]
)
_FINISH_TRIP_FIELDS.update(
    {
        "eq_id[]": {"type": "array", "items": {"type": "string"}},
        "eq_qty[]": {"type": "array", "items": {"type": "string"}},
        "eq_min[]": {"type": "array", "items": {"type": "string"}},
    }
)

_FUEL_FIELDS = _string_fields(
    ["vehicle_id", "date", "driver", "odometer", "liters", "cost", "notes"]
)
_MAINTENANCE_FIELDS = _string_fields(
    [
        "vehicle_id",
        "date",
        "description",
        "odometer",
        "cost",
        "notes",
        "status",
        "priority",
        "due_date",
    ]
)
_QUICK_FUEL_FIELDS = _string_fields(["vehicle_id", "liters", "cost", "notes", "driver", "date"])
_QUICK_MAINTENANCE_FIELDS = _string_fields(["vehicle_id", "description", "priority", "notes"])


def build_openapi() -> dict[str, Any]:
    return {
        "openapi": VERSION,
        "info": {
            "title": "OSP Logbook API",
            "description": (
                "REST API aplikacji OSP Logbook (ewidencja wyjazdów, tankowań "
                "i serwisu dla jednej OSP). Sesja cookie; mutujące żądania "
                "wymagają tokenu CSRF w nagłówku `X-CSRFToken` lub w polu "
                "formularza `_csrf_token`. Endpointy zapisu przyjmują "
                "`application/x-www-form-urlencoded` i `multipart/form-data`, "
                "nie JSON."
            ),
            "version": "1.0.0",
            "license": {"name": "MIT"},
        },
        "servers": [{"url": "/"}],
        "tags": [
            {"name": "status", "description": "Health check"},
            {"name": "trips", "description": "Ewidencja wyjazdów (szybka forma)"},
            {"name": "fuel", "description": "Tankowania"},
            {"name": "maintenance", "description": "Serwis pojazdów"},
            {"name": "vehicles", "description": "Informacje o pojazdach"},
            {"name": "search", "description": "Wyszukiwanie"},
            {"name": "import", "description": "Import danych"},
            {"name": "auth", "description": "Uwierzytelnianie"},
            {"name": "drivers", "description": "Słowniki kierowców"},
            {"name": "history", "description": "Historia zmian rekordów"},
        ],
        "paths": {
            "/health": {
                "get": {
                    "tags": ["status"],
                    "summary": "Health check (dla load balancerów / Render)",
                    "responses": {
                        "200": {"description": "OK"},
                        "500": {"description": "Baza danych niedostępna"},
                    },
                }
            },
            "/api/trips": {
                "post": {
                    "tags": ["trips"],
                    "summary": "Dodanie lub rozpoczęcie wyjazdu",
                    "description": (
                        "Pełny formularz (licznik końcowy, `trip_mode=completed`) "
                        "zapisuje zakończony wyjazd; formularz szybki tworzy "
                        "aktywny wyjazd. Odpowiedź zawiera `trip_id`."
                    ),
                    "parameters": [_csrf_header()],
                    "requestBody": _form_body(
                        _TRIP_FIELDS,
                        "Pola formularza wyjazdu (licznik początkowy jest wymagany). "
                        "Cel wyjazdu można podać jako `purpose` albo wybrać "
                        "`purpose_select`; dla `purpose_select=__inne__` tekst "
                        "pochodzi z `purpose_custom`.",
                        required_fields=["vehicle_id", "date", "driver"],
                        required_any_of=[
                            {"required": ["purpose"]},
                            {"required": ["purpose_select"]},
                        ],
                    ),
                    "responses": {
                        "200": {"description": "Wyjazd zapisany lub rozpoczęty"},
                        "400": {"description": "Błąd walidacji"},
                        "401": {"description": "Brak sesji"},
                        "403": {"description": "Błędny lub brakujący token CSRF"},
                        "429": {"description": "Przekroczono rate limit"},
                        "500": {"description": "Błąd zapisu po stronie serwera"},
                    },
                }
            },
            "/api/session": {
                "get": {
                    "tags": ["auth"],
                    "summary": "Bieżąca sesja i token CSRF",
                    "description": (
                        "Zwraca token CSRF do nagłówka `X-CSRFToken`. Nie przekierowuje "
                        "na logowanie: brak sesji to 401 niezależnie od typu klienta."
                    ),
                    "responses": {
                        "200": {"description": "`user_id` i `csrf_token` zalogowanego użytkownika"},
                        "401": {"description": "Brak sesji"},
                    },
                }
            },
            "/api/trips/active": {
                "get": {
                    "tags": ["trips"],
                    "summary": "Aktywny wyjazd (opcjonalnie dla pojazdu)",
                    "parameters": [
                        {
                            "name": "vehicle_id",
                            "in": "query",
                            "required": False,
                            "schema": {"type": "string"},
                            "description": "Ogranicza wynik do jednego pojazdu.",
                        }
                    ],
                    "responses": {
                        "200": {
                            "description": (
                                "`active` to dane aktywnego wyjazdu albo `null`, gdy go nie ma"
                            )
                        },
                        "302": {"description": "Przekierowanie na logowanie (brak sesji)"},
                        "401": {
                            "description": (
                                "Sesja wygasła (nieaktywność) - odpowiedź JSON dla klienta "
                                "JSON/AJAX; bez sesji w ogóle jest 302"
                            )
                        },
                    },
                }
            },
            "/api/trips/{trip_id}/finish": {
                "post": {
                    "tags": ["trips"],
                    "summary": "Zakończenie aktywnego wyjazdu",
                    "parameters": [
                        _csrf_header(),
                        {
                            "name": "trip_id",
                            "in": "path",
                            "required": True,
                            "schema": {"type": "integer"},
                        },
                    ],
                    "requestBody": _form_body(
                        _FINISH_TRIP_FIELDS,
                        "Licznik końcowy (`odo_end`) jest wymagany.",
                        required_fields=["odo_end"],
                    ),
                    "responses": {
                        "200": {"description": "Wyjazd zakończony; odpowiedź zawiera `trip_id`"},
                        "400": {"description": "Błąd walidacji"},
                        "401": {"description": "Brak sesji"},
                        "403": {"description": "Błędny token CSRF lub brak uprawnień"},
                        "404": {"description": "Wyjazd nie istnieje"},
                        "429": {"description": "Przekroczono rate limit"},
                        "500": {"description": "Błąd zapisu po stronie serwera"},
                    },
                }
            },
            "/api/fuel": {
                "post": {
                    "tags": ["fuel"],
                    "summary": "Dodanie tankowania",
                    "parameters": [_csrf_header()],
                    "requestBody": _form_body(
                        _FUEL_FIELDS,
                        "Pola formularza tankowania.",
                        required_fields=["vehicle_id", "date", "driver", "liters"],
                    ),
                    "responses": {
                        "200": {"description": "Tankowanie zapisane"},
                        "400": {"description": "Błąd walidacji"},
                        "401": {"description": "Brak sesji"},
                        "403": {"description": "Błędny token CSRF"},
                        "429": {"description": "Przekroczono rate limit"},
                        "500": {"description": "Błąd zapisu po stronie serwera"},
                    },
                }
            },
            "/api/maintenance": {
                "post": {
                    "tags": ["maintenance"],
                    "summary": "Dodanie wpisu serwisowego",
                    "parameters": [_csrf_header()],
                    "requestBody": _form_body(
                        _MAINTENANCE_FIELDS,
                        "Pola formularza wpisu serwisowego.",
                        required_fields=["vehicle_id", "date", "description"],
                    ),
                    "responses": {
                        "200": {"description": "Wpis serwisowy zapisany"},
                        "400": {"description": "Błąd walidacji"},
                        "401": {"description": "Brak sesji"},
                        "403": {"description": "Błędny token CSRF"},
                        "429": {"description": "Przekroczono rate limit"},
                        "500": {"description": "Błąd zapisu po stronie serwera"},
                    },
                }
            },
            "/api/quick-fuel": {
                "post": {
                    "tags": ["fuel"],
                    "summary": "Szybkie tankowanie z formularza main",
                    "parameters": [_csrf_header()],
                    "requestBody": _form_body(
                        _QUICK_FUEL_FIELDS,
                        "Minimalny zestaw pól; `vehicle_id` i `liters` są wymagane.",
                        required_fields=["vehicle_id", "liters"],
                    ),
                    "responses": {
                        "200": {"description": "Zapisano"},
                        "400": {"description": "Błąd walidacji"},
                        "401": {"description": "Brak sesji"},
                        "403": {"description": "Błędny token CSRF"},
                        "429": {"description": "Przekroczono rate limit"},
                        "500": {"description": "Błąd zapisu po stronie serwera"},
                    },
                }
            },
            "/api/quick-maintenance": {
                "post": {
                    "tags": ["maintenance"],
                    "summary": "Szybki wpis serwisowy z formularza main",
                    "parameters": [_csrf_header()],
                    "requestBody": _form_body(
                        _QUICK_MAINTENANCE_FIELDS,
                        "Minimalny zestaw pól; `vehicle_id` i `description` są wymagane.",
                        required_fields=["vehicle_id", "description"],
                    ),
                    "responses": {
                        "200": {"description": "Zapisano"},
                        "400": {"description": "Błąd walidacji"},
                        "401": {"description": "Brak sesji"},
                        "403": {"description": "Błędny token CSRF"},
                        "429": {"description": "Przekroczono rate limit"},
                        "500": {"description": "Błąd zapisu po stronie serwera"},
                    },
                }
            },
            "/api/quick-status": {
                "get": {
                    "tags": ["vehicles"],
                    "summary": "Status pojazdów i danych dla pulpitu",
                    "responses": {
                        "200": {"description": "Status pojazdów"},
                        "302": {"description": "Przekierowanie na logowanie (brak sesji)"},
                        "401": {
                            "description": (
                                "Sesja wygasła (nieaktywność) - odpowiedź JSON dla klienta "
                                "JSON/AJAX; bez sesji w ogóle jest 302"
                            )
                        },
                        "429": {"description": "Przekroczono rate limit"},
                    },
                }
            },
            "/api/vehicle/{vid}/last_km": {
                "get": {
                    "tags": ["vehicles"],
                    "summary": "Ostatni odczyt licznika pojazdu",
                    "parameters": [
                        {
                            "name": "vid",
                            "in": "path",
                            "required": True,
                            "schema": {"type": "integer"},
                        }
                    ],
                    "responses": {
                        "200": {"description": "Ostatni kilometr"},
                        "302": {"description": "Przekierowanie na logowanie (brak sesji)"},
                        "401": {
                            "description": (
                                "Sesja wygasła (nieaktywność) - odpowiedź JSON dla klienta "
                                "JSON/AJAX; bez sesji w ogóle jest 302"
                            )
                        },
                        "429": {"description": "Przekroczono rate limit"},
                    },
                }
            },
            "/api/vehicle/{vid}/equipment": {
                "get": {
                    "tags": ["vehicles"],
                    "summary": "Lista sprzętu pojazdu",
                    "parameters": [
                        {
                            "name": "vid",
                            "in": "path",
                            "required": True,
                            "schema": {"type": "integer"},
                        }
                    ],
                    "responses": {
                        "200": {"description": "Lista sprzętu"},
                        "302": {"description": "Przekierowanie na logowanie (brak sesji)"},
                        "401": {
                            "description": (
                                "Sesja wygasła (nieaktywność) - odpowiedź JSON dla klienta "
                                "JSON/AJAX; bez sesji w ogóle jest 302"
                            )
                        },
                        "429": {"description": "Przekroczono rate limit"},
                    },
                }
            },
            "/api/drivers": {
                "get": {
                    "tags": ["drivers"],
                    "summary": "Słownik kierowców",
                    "responses": {
                        "200": {"description": "Lista kierowców"},
                        "302": {"description": "Przekierowanie na logowanie (brak sesji)"},
                        "401": {
                            "description": (
                                "Sesja wygasła (nieaktywność) - odpowiedź JSON dla klienta "
                                "JSON/AJAX; bez sesji w ogóle jest 302"
                            )
                        },
                        "429": {"description": "Przekroczono rate limit"},
                    },
                }
            },
            "/api/search": {
                "get": {
                    "tags": ["search"],
                    "summary": "Wyszukiwanie w rejestrach",
                    "parameters": [
                        {
                            "name": "q",
                            "in": "query",
                            "required": True,
                            "schema": {"type": "string"},
                        }
                    ],
                    "responses": {
                        "200": {"description": "Wyniki"},
                        "302": {"description": "Przekierowanie na logowanie (brak sesji)"},
                        "401": {
                            "description": (
                                "Sesja wygasła (nieaktywność) - odpowiedź JSON dla klienta "
                                "JSON/AJAX; bez sesji w ogóle jest 302"
                            )
                        },
                        "429": {"description": "Przekroczono rate limit"},
                    },
                }
            },
            "/api/history/{table}/{record_id}": {
                "get": {
                    "tags": ["history"],
                    "summary": "Historia zmian rekordu",
                    "parameters": [
                        {
                            "name": "table",
                            "in": "path",
                            "required": True,
                            "schema": {"type": "string", "enum": ["trips", "fuel", "maintenance"]},
                        },
                        {
                            "name": "record_id",
                            "in": "path",
                            "required": True,
                            "schema": {"type": "integer"},
                        },
                    ],
                    "responses": {
                        "200": {"description": "Historia"},
                        "302": {"description": "Przekierowanie na logowanie (brak sesji)"},
                        "401": {
                            "description": (
                                "Sesja wygasła (nieaktywność) - odpowiedź JSON dla klienta "
                                "JSON/AJAX; bez sesji w ogóle jest 302"
                            )
                        },
                        "400": {"description": "Nieprawidłowa tabela"},
                        "429": {"description": "Przekroczono rate limit"},
                    },
                }
            },
            "/api/import/csv": {
                "post": {
                    "tags": ["import"],
                    "summary": "Import tankowań z pliku CSV",
                    "parameters": [_csrf_header()],
                    "requestBody": {
                        "required": True,
                        "content": {
                            "multipart/form-data": {
                                "schema": {
                                    "type": "object",
                                    "properties": {
                                        "file": {
                                            "type": "string",
                                            "format": "binary",
                                            "description": (
                                                "Plik .csv w UTF-8 (limit 5 MB na plik). "
                                                "W produkcji całe żądanie jest dodatkowo "
                                                "ograniczone do 2 MiB (`MAX_CONTENT_LENGTH`, "
                                                "nginx `client_max_body_size 2M`), a limit "
                                                "samego pliku wynosi wtedy 2 MiB minus 16 KiB "
                                                "rezerwy na narzut multipart, czyli 2 080 768 "
                                                "bajtów. Większy plik dostaje 400 z "
                                                "komunikatem o limicie."
                                            ),
                                        },
                                        "import_key": {
                                            "type": "string",
                                            "pattern": "^[A-Za-z0-9-]{8,64}$",
                                            "description": (
                                                "Opcjonalny klucz idempotencji (np. UUID) dla "
                                                "jednego pliku. Ponowne wysłanie z tym samym "
                                                "kluczem przez tego samego użytkownika w ciągu "
                                                "7 dni zwraca pierwotny wynik (`replayed: true`) "
                                                "i nie dodaje wpisów drugi raz. Limit rozmiaru "
                                                "jest sprawdzany przy każdym żądaniu "
                                                "(przeglądarka, nginx, Flask), "
                                                "jeszcze przed odczytem "
                                                "pokwitowania, więc po obniżeniu limitu "
                                                "powtórka zatwierdzonego pliku może zostać "
                                                "odrzucona (413 lub 400), bez duplikowania "
                                                "wpisów; przed obniżeniem limitu odczekaj 7 dni "
                                                "albo uzgodnij importy."
                                            ),
                                        },
                                    },
                                    "required": ["file"],
                                }
                            }
                        },
                    },
                    "responses": {
                        "200": {
                            "description": (
                                "Zaimportowano. Pole `outcome`: `imported` (zapisano "
                                "wiersze) albo `replayed` (ten sam klucz już wcześniej "
                                "zatwierdzony, zwrócono pierwotny wynik). Z kluczem "
                                "`import_key` partia bez poprawnych wierszy, dla której "
                                "nie ma pokwitowania, zwraca `outcome: no_rows`: to "
                                "wynik tylko tego żądania, a nie ustalony wynik klucza; "
                                "klient zachowuje klucz i może ponowić ten sam plik. "
                                "Bez klucza partia bez poprawnych wierszy również zwraca "
                                "`outcome: no_rows` (nic nie zapisano), nigdy "
                                "`imported`."
                            )
                        },
                        "400": {"description": "Błąd pliku"},
                        "401": {"description": "Brak sesji"},
                        "413": {
                            "description": (
                                "Żądanie za duże (produkcja: ponad 2 MiB). Odpowiedź JSON "
                                "z `code: payload_too_large` zwraca Flask oraz nginx w "
                                "dokumentowanej konfiguracji (`location /api/` z "
                                "`error_page 413 = @json413`). W konfiguracji bez tego "
                                "bloku nginx odrzuca zbyt duże żądanie przed Flaskiem i "
                                "odpowiada stroną HTML 413; nic nie zostało zaimportowane."
                            )
                        },
                        "403": {"description": "Błędny token CSRF"},
                        "429": {"description": "Przekroczono rate limit"},
                        "500": {
                            "description": (
                                "Nieokreślony wynik zapisu (np. błąd bazy przy zatwierdzaniu): "
                                "JSON z `outcome: unknown` i "
                                "`code: import_outcome_unknown`. Partia "
                                "mogła zostać zapisana: nie zaczynaj nowego importu, sprawdź "
                                "listę tankowań. Jeśli pierwotne żądanie miało `import_key`, "
                                "ponów ten sam plik z tym samym kluczem. Bez klucza najpierw "
                                "uzgodnij wpisy tankowań lub dziennik zdarzeń, zanim wyślesz "
                                "plik ponownie."
                            )
                        },
                    },
                }
            },
            "/login": {
                "post": {
                    "tags": ["auth"],
                    "summary": "Zalogowanie (formularz)",
                    "parameters": [_csrf_header()],
                    "requestBody": _form_body_alternatives(
                        "Krok hasła wysyła `username` i `password`; krok MFA, po "
                        "poprawnym haśle, wysyła tylko `twofa_code`. Token CSRF "
                        "idzie w nagłówku albo w `_csrf_token`.",
                        [
                            {
                                "type": "object",
                                "description": "Krok 1: nazwa użytkownika i hasło",
                                "properties": _string_fields(
                                    ["username", "password", "_csrf_token"]
                                ),
                                "required": ["username", "password"],
                            },
                            {
                                "type": "object",
                                "description": "Krok 2: kod TOTP po poprawnym haśle",
                                "properties": _string_fields(["twofa_code", "_csrf_token"]),
                                "required": ["twofa_code"],
                            },
                        ],
                    ),
                    "responses": {
                        "302": {
                            "description": (
                                "Przekierowanie. Udane logowanie kieruje na pulpit, a "
                                "odrzucony token CSRF w formularzu przeglądarkowym na "
                                "`/login` (na pulpit, gdy sesja jest już zalogowana, "
                                "więc wtedy `Location` nie odróżnia obu przypadków). "
                                "Czy logowanie się udało, sprawdź przez "
                                "`GET /api/session` (200 = zalogowano)."
                            )
                        },
                        "200": {
                            "description": (
                                "Formularz wyświetlony ponownie (błędne dane, blokada lub krok 2FA)"
                            )
                        },
                        "403": {
                            "description": (
                                "Błędny lub brakujący token CSRF dla klienta JSON/AJAX "
                                "(`Accept: application/json` albo `X-Requested-With`); "
                                "odpowiedź ma kod `csrf_invalid`."
                            )
                        },
                        "429": {"description": "Przekroczono rate limit"},
                    },
                }
            },
            "/logout": {
                "post": {
                    "tags": ["auth"],
                    "summary": "Wylogowanie",
                    "parameters": [_csrf_header()],
                    "requestBody": _form_body(
                        _string_fields(["_csrf_token"]),
                        "Token CSRF można też wysłać w nagłówku.",
                        required=False,
                    ),
                    "responses": {
                        "302": {"description": "Przekierowanie na logowanie"},
                        "403": {"description": "Błędny token CSRF"},
                    },
                }
            },
        },
        "components": {
            "securitySchemes": {
                "cookieAuth": {"type": "apiKey", "in": "cookie", "name": "session"},
            }
        },
        "security": [{"cookieAuth": []}],
    }
