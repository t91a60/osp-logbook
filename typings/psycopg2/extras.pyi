"""Typing overrides for psycopg2.extras.

``backend/db.get_cursor`` always creates cursors with ``RealDictCursor``, so
rows are dict-like at runtime (``RealDictRow``), not tuples. These stubs teach
pyright the real row shapes used across routes and repositories.
"""

from __future__ import annotations

from typing import Any

from .extensions import cursor as _BaseCursor

RealDictRow = dict[str, Any]

def execute_values(
    cur: _BaseCursor,
    sql: str,
    argslist: Any,
    template: str | None = None,
    page_size: int = 100,
    fetch: bool = False,
) -> None: ...

class RealDictCursor(_BaseCursor):
    def fetchone(self) -> RealDictRow | None: ...
    def fetchall(self) -> list[RealDictRow]: ...
    def fetchmany(self, size: int = ...) -> list[RealDictRow]: ...
    def __enter__(self) -> RealDictCursor: ...
