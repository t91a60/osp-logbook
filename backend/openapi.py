"""OpenAPI 3.0 specification for the OSP Logbook REST API.

Served as JSON at ``/api/openapi.json``. The document covers the JSON
endpoints consumed by the PWA (`backend/routes/api.py`) plus the health
check. HTML pages are session-based and left out of the API surface.
"""

from __future__ import annotations

from typing import Any

VERSION = "3.0.3"


def build_openapi() -> dict[str, Any]:
    return {
        "openapi": VERSION,
        "info": {
            "title": "OSP Logbook API",
            "description": (
                "REST API aplikacji OSP Logbook (ewidencja wyjazdów, tankowań "
                "i serwisu dla jednej OSP). Sesja cookie, CSRF przez nagłówek "
                "X-CSRF-Token lub pole formularza `_csrf_token`."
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
                    "responses": {"200": {"description": "OK"}},
                }
            },
            "/api/trips": {
                "post": {
                    "tags": ["trips"],
                    "summary": "Dodanie wyjazdu",
                    "requestBody": {"content": {"application/json": {}}},
                    "responses": {
                        "201": {"description": "Utworzono wyjazd"},
                        "400": {"description": "Błąd walidacji"},
                        "401": {"description": "Brak sesji"},
                        "403": {"description": "Błędny lub brakujący token CSRF"},
                        "429": {"description": "Przekroczono rate limit"},
                    },
                }
            },
            "/api/fuel": {
                "post": {
                    "tags": ["fuel"],
                    "summary": "Dodanie tankowania",
                    "requestBody": {"content": {"application/json": {}}},
                    "responses": {
                        "201": {"description": "Utworzono tankowanie"},
                        "400": {"description": "Błąd walidacji"},
                        "401": {"description": "Brak sesji"},
                        "403": {"description": "Błędny token CSRF"},
                        "429": {"description": "Przekroczono rate limit"},
                    },
                }
            },
            "/api/maintenance": {
                "post": {
                    "tags": ["maintenance"],
                    "summary": "Dodanie wpisu serwisowego",
                    "requestBody": {"content": {"application/json": {}}},
                    "responses": {
                        "201": {"description": "Utworzono wpis serwisowy"},
                        "400": {"description": "Błąd walidacji"},
                        "401": {"description": "Brak sesji"},
                        "403": {"description": "Błędny token CSRF"},
                        "429": {"description": "Przekroczono rate limit"},
                    },
                }
            },
            "/api/quick-fuel": {
                "post": {
                    "tags": ["fuel"],
                    "summary": "Szybkie tankowanie z formularza main",
                    "requestBody": {"content": {"application/json": {}}},
                    "responses": {
                        "200": {"description": "Zapisano"},
                        "400": {"description": "Błąd walidacji"},
                        "401": {"description": "Brak sesji"},
                        "403": {"description": "Błędny token CSRF"},
                        "429": {"description": "Przekroczono rate limit"},
                    },
                }
            },
            "/api/quick-maintenance": {
                "post": {
                    "tags": ["maintenance"],
                    "summary": "Szybki wpis serwisowy z formularza main",
                    "requestBody": {"content": {"application/json": {}}},
                    "responses": {
                        "200": {"description": "Zapisano"},
                        "400": {"description": "Błąd walidacji"},
                        "401": {"description": "Brak sesji"},
                        "403": {"description": "Błędny token CSRF"},
                        "429": {"description": "Przekroczono rate limit"},
                    },
                }
            },
            "/api/quick-status": {
                "get": {
                    "tags": ["vehicles"],
                    "summary": "Status pojazdów i danych dla pulpitu",
                    "responses": {
                        "200": {"description": "Status pojazdów"},
                        "401": {"description": "Brak sesji"},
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
                        "401": {"description": "Brak sesji"},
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
                        "401": {"description": "Brak sesji"},
                    },
                }
            },
            "/api/drivers": {
                "get": {
                    "tags": ["drivers"],
                    "summary": "Słownik kierowców",
                    "responses": {
                        "200": {"description": "Lista kierowców"},
                        "401": {"description": "Brak sesji"},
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
                        "401": {"description": "Brak sesji"},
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
                            "schema": {"type": "string"},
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
                        "401": {"description": "Brak sesji"},
                    },
                }
            },
            "/api/import/csv": {
                "post": {
                    "tags": ["import"],
                    "summary": "Import danych z pliku CSV",
                    "requestBody": {
                        "content": {"multipart/form-data": {"schema": {"type": "object"}}}
                    },
                    "responses": {
                        "200": {"description": "Zaimportowano"},
                        "400": {"description": "Błąd pliku"},
                        "401": {"description": "Brak sesji"},
                        "403": {"description": "Błędny token CSRF"},
                    },
                }
            },
            "/login": {
                "post": {
                    "tags": ["auth"],
                    "summary": "Zalogowanie (formularz)",
                    "requestBody": {
                        "content": {
                            "application/x-www-form-urlencoded": {"schema": {"type": "object"}}
                        }
                    },
                    "responses": {
                        "200": {"description": "Zalogowano"},
                        "302": {"description": "Przekierowanie (wymaga 2FA gdy włączone)"},
                        "401": {"description": "Niepoprawne dane"},
                        "429": {"description": "Przekroczono rate limit"},
                    },
                }
            },
            "/logout": {
                "post": {
                    "tags": ["auth"],
                    "summary": "Wylogowanie",
                    "requestBody": {
                        "content": {
                            "application/x-www-form-urlencoded": {"schema": {"type": "object"}}
                        }
                    },
                    "responses": {
                        "200": {"description": "Wylogowano"},
                        "302": {"description": "Przekierowanie na logowanie"},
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
