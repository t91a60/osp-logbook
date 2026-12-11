"""Shared full-text search for the HTML and JSON search endpoints.

Both ``/search`` and ``/api/search`` call :func:`search_all` so they query the
same columns and return the same row shape.  Each source (trips, fuel,
maintenance) contributes at most 20 rows.
"""

from __future__ import annotations

from typing import Any

from backend.db import get_cursor, get_db

MIN_QUERY_LENGTH = 2
MAX_QUERY_LENGTH = 100
PUBLIC_FIELDS = ("type", "id", "date", "vehicle", "driver", "description")


def _shape(row: dict[str, Any]) -> dict[str, Any]:
    """Normalise a source row into the shape shared by both endpoints."""
    vehicle = row.get("vname") or ""
    return {
        "type": row["type"],
        "id": row["id"],
        "date": str(row["date"]),
        "vehicle": vehicle,
        "vname": vehicle,
        "driver": row.get("driver") or "",
        "description": row.get("description") or row.get("notes") or "",
    }


def public_row(row: dict[str, Any]) -> dict[str, Any]:
    """Fields exposed by the JSON endpoint (an allowlist, so new columns stay private)."""
    return {key: row[key] for key in PUBLIC_FIELDS}


def _escape_like(value: str) -> str:
    """Escape ILIKE wildcards so percent and underscore in user input match literally."""
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def search_all(query: str) -> list[dict[str, Any]]:
    """Search trips, fuel and maintenance for *query*.

    Returns one list with a uniform row shape.  The query validation lives
    here too, so the HTML and JSON endpoints accept exactly the same input.
    """
    query = query.strip()
    if len(query) < MIN_QUERY_LENGTH or len(query) > MAX_QUERY_LENGTH:
        return []

    pattern = f"%{_escape_like(query)}%"
    conn = get_db()
    cur = get_cursor(conn)
    try:
        cur.execute(
            """
            SELECT 'trip' AS type, t.id, t.date, t.driver,
                   t.purpose AS description, t.notes, v.name AS vname
            FROM trips t
            JOIN vehicles v ON t.vehicle_id = v.id
            WHERE t.deleted_at IS NULL
              AND (t.driver ILIKE %s OR t.purpose ILIKE %s OR t.notes ILIKE %s)
            ORDER BY t.date DESC
            LIMIT 20
            """,
            (pattern, pattern, pattern),
        )
        rows = [dict(row) for row in cur.fetchall()]

        cur.execute(
            """
            SELECT 'fuel' AS type, f.id, f.date, f.driver,
                   f.notes AS description, f.notes, v.name AS vname
            FROM fuel f
            JOIN vehicles v ON f.vehicle_id = v.id
            WHERE f.deleted_at IS NULL
              AND (f.driver ILIKE %s OR f.notes ILIKE %s)
            ORDER BY f.date DESC
            LIMIT 20
            """,
            (pattern, pattern),
        )
        rows.extend(dict(row) for row in cur.fetchall())

        cur.execute(
            """
            SELECT 'maintenance' AS type, m.id, m.date,
                   m.description, m.notes, v.name AS vname
            FROM maintenance m
            JOIN vehicles v ON m.vehicle_id = v.id
            WHERE m.deleted_at IS NULL
              AND (m.description ILIKE %s OR m.notes ILIKE %s)
            ORDER BY m.date DESC
            LIMIT 20
            """,
            (pattern, pattern),
        )
        rows.extend(dict(row) for row in cur.fetchall())
    finally:
        cur.close()

    return [_shape(row) for row in rows]
