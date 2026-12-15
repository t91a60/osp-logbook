from __future__ import annotations

from collections.abc import Callable
from typing import Any

from psycopg2.extras import execute_values

from backend.db import get_cursor, get_db
from backend.domain.exceptions import ForbiddenError, NotFoundError
from backend.helpers import build_date_where, paginate, parse_positive_int
from backend.infrastructure.repositories.base import BaseRepository, _to_float, _to_int
from backend.infrastructure.repositories.protocols import FuelRepositoryProtocol
from backend.services.cache_service import invalidate_prefix, invalidate_tags


class FuelRepository(BaseRepository, FuelRepositoryProtocol):
    def add(
        self,
        vehicle_id: int | str | None,
        date_val: str,
        driver: str,
        odometer: int | str | None,
        liters: float | str | None,
        cost: float | str | None,
        notes: str,
        added_by: str,
    ) -> None:
        conn = get_db()
        vehicle_id = _to_int(vehicle_id)
        odometer = _to_int(odometer)
        liters = _to_float(liters)
        cost = _to_float(cost)

        try:
            with get_cursor(conn) as cur:
                cur.execute(
                    """
                    INSERT INTO fuel
                        (vehicle_id, date, driver, odometer, liters, cost, notes, added_by)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                """,
                    (
                        vehicle_id,
                        date_val,
                        driver,
                        odometer,
                        liters,
                        cost,
                        notes,
                        added_by,
                    ),
                )
            conn.commit()
            # Invalidate dashboard snapshot, tagged dashboard reads and last-km cache
            # so UIs refresh immediately.
            try:
                invalidate_prefix("dashboard:")
                invalidate_prefix(f"api:last_km:{vehicle_id}")
                invalidate_tags(["dashboard"])
            except Exception:
                pass
        except Exception:
            conn.rollback()
            raise

    def import_receipt(self, cur: Any, tag: str, user_id: int | None, days: int) -> str | None:
        """Details of the newest committed import of this account with this key tag.

        Matched on the account id (audit_log.user_id), never the reusable username;
        entries without a user id (legacy or deleted accounts) do not match.
        """
        if user_id is None:
            return None
        cur.execute(
            "SELECT details FROM audit_log"
            " WHERE action = 'Import' AND object = 'Tankowanie' AND user_id = %s"
            " AND created_at > now() - make_interval(days => %s)"
            " AND details LIKE %s ORDER BY id DESC LIMIT 1",
            (user_id, days, f"{tag}%"),
        )
        row = cur.fetchone()
        return str(row["details"]) if row else None

    def find_import_receipt(self, tag: str, user_id: int | None, days: int) -> str | None:
        """Read-only receipt lookup used before validating a keyed import."""
        conn = get_db()
        try:
            with get_cursor(conn) as cur:
                return self.import_receipt(cur, tag, user_id, days)
        finally:
            # Release the read transaction; nothing was written.
            conn.rollback()

    def locked_import_receipt(
        self, tag: str, user_id: int | None, key: str, days: int
    ) -> str | None:
        """Receipt lookup under the account+key advisory lock.

        Used when a keyed batch has no valid rows: it waits for a concurrent
        request with the same key to finish, so a receipt it committed is seen.
        """
        conn = get_db()
        try:
            with get_cursor(conn) as cur:
                cur.execute(
                    "SELECT pg_advisory_xact_lock(hashtext(%s))",
                    (f"fuel-import:{user_id}:{key}",),
                )
                return self.import_receipt(cur, tag, user_id, days)
        finally:
            # Ends the transaction and releases the lock; nothing was written.
            conn.rollback()

    def add_many(
        self,
        entries: list[dict[str, Any]],
        *,
        audit: Callable[[Any], None] | None = None,
        guard: Callable[[Any], bool] | None = None,
    ) -> int:
        """Insert many fuel rows in one transaction; returns inserted count.

        The guard callback runs first in that transaction; when it returns True
        the batch is a replay of one that is already committed, nothing is
        written and 0 is returned.

        ``audit`` runs inside the same transaction, so the rows and the audit
        entry commit or roll back together.
        """
        if not entries:
            return 0
        conn = get_db()
        vehicle_ids = sorted({vid for e in entries if (vid := _to_int(e.get("vehicle_id")))})
        rows = [
            (
                _to_int(e.get("vehicle_id")),
                e["date_val"],
                e["driver"],
                _to_int(e.get("odometer")),
                _to_float(e.get("liters")),
                _to_float(e.get("cost")),
                e.get("notes", ""),
                e.get("added_by", ""),
            )
            for e in entries
        ]
        try:
            with get_cursor(conn) as cur:
                if guard is not None and guard(cur):
                    conn.rollback()  # releases the guard's transaction lock
                    return 0
                execute_values(
                    cur,
                    """
                    INSERT INTO fuel
                        (vehicle_id, date, driver, odometer, liters, cost, notes, added_by)
                    VALUES %s
                    """,
                    rows,
                )
                # execute_values sends one statement per page, so rowcount
                # reflects only the final page; every prepared row is committed.
                inserted = len(rows)
                if audit is not None:
                    audit(cur)
            conn.commit()
            # One invalidation for the whole batch instead of per row.
            try:
                invalidate_prefix("dashboard:")
                for vid in vehicle_ids:
                    invalidate_prefix(f"api:last_km:{vid}")
                invalidate_tags(["dashboard"])
            except Exception:
                pass
            return inserted
        except Exception:
            conn.rollback()
            raise

    def get_by_id(self, entry_id: int | str) -> dict | None:
        """Return a single fuel row by primary key (with vname JOIN), or None."""
        conn = get_db()
        cur = get_cursor(conn)
        try:
            cur.execute(
                """
                SELECT f.*, v.name AS vname
                FROM fuel f
                JOIN vehicles v ON f.vehicle_id = v.id
                WHERE f.id = %s
                  AND f.deleted_at IS NULL
                LIMIT 1
                """,
                (entry_id,),
            )
            return cur.fetchone()
        finally:
            cur.close()

    def update(
        self,
        entry_id: int | str,
        vehicle_id: int | str | None,
        date_val: str,
        driver: str,
        odometer: int | str | None,
        liters: float | str | None,
        cost: float | str | None,
        notes: str,
    ) -> None:
        """Update all mutable fields of a fuel entry. Raises NotFoundError if missing."""
        conn = get_db()
        vehicle_id = _to_int(vehicle_id)
        odometer = _to_int(odometer)
        liters = _to_float(liters)
        cost = _to_float(cost)

        try:
            with get_cursor(conn) as cur:
                cur.execute(
                    """
                    UPDATE fuel
                    SET vehicle_id = %s,
                        date       = %s,
                        driver     = %s,
                        odometer   = %s,
                        liters     = %s,
                        cost       = %s,
                        notes      = %s
                    WHERE id = %s
                      AND deleted_at IS NULL
                    """,
                    (vehicle_id, date_val, driver, odometer, liters, cost, notes, entry_id),
                )
                if cur.rowcount == 0:
                    raise NotFoundError("Wpis tankowania nie istnieje.")
            conn.commit()
            try:
                invalidate_prefix("dashboard:")
                invalidate_prefix(f"api:last_km:{vehicle_id}")
                invalidate_tags(["dashboard"])
            except Exception:
                pass
        except Exception:
            conn.rollback()
            raise

    def delete(
        self,
        entry_id: int | str,
        requester: str,
        *,
        is_admin: bool = False,
    ) -> None:
        """Delete a fuel entry.

        Raises:
            NotFoundError: when the entry does not exist.
            ForbiddenError: when the requester is neither the author nor an admin.
        """
        conn = get_db()
        cur = get_cursor(conn)
        try:
            cur.execute(
                """
                SELECT id, added_by, vehicle_id
                FROM fuel
                WHERE id = %s
                  AND deleted_at IS NULL
                LIMIT 1
                """,
                (entry_id,),
            )
            row = cur.fetchone()
            if not row:
                raise NotFoundError("Wpis tankowania nie istnieje.")
            if not is_admin and row.get("added_by") != requester:
                raise ForbiddenError("Brak uprawnień do usunięcia wpisu tankowania.")

            vid = row.get("vehicle_id")
            self.soft_delete("fuel", entry_id, cur=cur)
            conn.commit()
            try:
                invalidate_prefix("dashboard:")
                invalidate_prefix(f"api:last_km:{vid}")
                invalidate_tags(["dashboard"])
            except Exception:
                pass
        except Exception:
            conn.rollback()
            raise
        finally:
            cur.close()

    def get_page(
        self,
        *,
        vehicle_id: str | int | None = None,
        okres: str = "",
        od: str = "",
        do_: str = "",
        page: int = 1,
    ) -> tuple[list[dict], int, int, int]:
        conn = get_db()
        cur = get_cursor(conn)
        try:
            page = parse_positive_int(page, default=1)
            where_parts = ["f.deleted_at IS NULL"]
            params = []

            if vehicle_id:
                where_parts.append("f.vehicle_id = %s")
                params.append(vehicle_id)

            date_parts, date_params = build_date_where(okres, od, do_, alias="f")
            where_parts += date_parts
            params += date_params

            where_sql = f"WHERE {' AND '.join(where_parts)}" if where_parts else ""

            base_sql = f"""
                SELECT f.*, v.name AS vname FROM fuel f
                JOIN vehicles v ON f.vehicle_id = v.id
                {where_sql}
                ORDER BY f.date DESC, f.created_at DESC
            """
            count_sql = (
                f"SELECT COUNT(*) AS count FROM fuel f "
                f"JOIN vehicles v ON f.vehicle_id = v.id {where_sql}"
            )

            return paginate(conn, cur, count_sql, params, base_sql, params, page)
        finally:
            cur.close()
