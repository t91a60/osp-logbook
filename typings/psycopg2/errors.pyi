"""Typing overrides for psycopg2.errors (SQLSTATE exception classes)."""

from __future__ import annotations

from typing import Any

class Error(Exception):
    def __init__(
        self, *args: Any, pgcode: str | None = None, pgerror: str | None = None
    ) -> None: ...
    pgcode: str | None
    pgerror: str | None

class UndefinedTable(Error): ...
class DuplicateTable(Error): ...
class UniqueViolation(Error): ...
class ForeignKeyViolation(Error): ...
