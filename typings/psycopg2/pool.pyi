"""Typing overrides for psycopg2.pool."""

from __future__ import annotations

from typing import Any

from . import extensions

class AbstractConnectionPool:
    def __init__(self, minconn: int, maxconn: int, *args: Any, **kwargs: Any) -> None: ...
    def getconn(self, key: Any = ...) -> extensions.connection: ...
    def putconn(
        self,
        conn: extensions.connection,
        close: bool = False,
        timeout: float | None = None,
    ) -> None: ...
    def closeall(self) -> None: ...

class ThreadedConnectionPool(AbstractConnectionPool): ...
