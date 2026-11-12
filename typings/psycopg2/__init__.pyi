"""Typing overrides for psycopg2 root module.

psycopg2-binary ships no type stubs; the typeshed entry types
``RealDictCursor.fetchone()`` as ``tuple[Any, ...] | None`` although in this
codebase rows are always ``RealDictRow`` (a ``dict[str, Any]``). Once any
module of a package is overridden via ``stubPath``, pyright stops merging in
typeshed's stubs for the whole package — so this stub re-declares the small
subset of the psycopg2 API used across the project.
"""

from __future__ import annotations

from . import errors as errors
from . import extensions as extensions
from . import extras as extras
from . import pool as pool
from .extensions import connection

class Error(Exception):
    pgcode: str | None

class DatabaseError(Error): ...
class OperationalError(DatabaseError): ...
class InterfaceError(DatabaseError): ...
class IntegrityError(DatabaseError): ...

def connect(
    dsn: str | None = ...,
    *,
    cursor_factory: object = ...,
    host: str | None = ...,
    port: int | str | None = ...,
    database: str | None = ...,
    user: str | None = ...,
    password: str | None = ...,
    **kwargs: object,
) -> connection: ...
