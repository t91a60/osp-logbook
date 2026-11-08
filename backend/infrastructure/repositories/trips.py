from __future__ import annotations

import logging

from backend.db import get_cursor, get_db
from backend.domain.exceptions import ForbiddenError, NotFoundError
from backend.domain.trips import TripStatus
from backend.helpers import (
    build_date_where,
    paginate,
    parse_positive_int,
)
from backend.infrastructure.repositories.base import BaseRepository, _to_int
from backend.infrastructure.repositories.protocols import TripRepositoryProtocol
from backend.services.cache_service import invalidate_prefix

logger = logging.getLogger(__name__)


class TripRepository(BaseRepository, TripRepositoryProtocol):
    def add(
        self,
        vehicle_id: int | str | None,
        date_val: str,
        driver: str,
        odo_start: int | str | None,
        odo_end: int | str | None,
        purpose: str,
        notes: str,
        added_by: str,
        *,
        time_start: str | None = None,
        time_end: str | None = None,
        equipment_used: list[dict] | None = None,
        status: TripStatus = TripStatus.COMPLETED,
        client_mutation_id: str | None = None,
    ) -> int:
        status = TripStatus(status)
        conn = get_db()
        vehicle_id = _to_int(vehicle_id)
        odo_start = _to_int(odo_start)
        odo_end = _to_int(odo_end)

        try:
            with get_cursor(conn) as cur:
                cur.execute(
                    """
                    INSERT INTO trips (vehicle_id, date, driver, odo_start, odo_end,
                                       purpose, notes, added_by, time_start, time_end, status,
                                       client_mutation_id)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                    RETURNING id
                """,
                    (
                        vehicle_id,
                        date_val,
                        driver,
                        odo_start,
                        odo_end,
                        purpose,
                        notes,
                        added_by,
                        time_start,
                        time_end,
                        status.value,
                        client_mutation_id,
                    ),
                )
                trip_row = cur.fetchone()
                if trip_row is None:
                    raise RuntimeError("Nie udało się utworzyć wyjazdu.")
                trip_id = trip_row["id"]

                if equipment_used:
                    eq_rows: list[tuple] = []
                    valid_ids = set()
                    for eq in equipment_used:
                        eq_id = _to_int(eq.get("equipment_id"))
                        if eq_id:
                            # Validate equipment exists and is not deleted
                            cur.execute(
                                "SELECT id FROM equipment WHERE id = %s",
                                (eq_id,),
                            )
                            if cur.fetchone():
                                valid_ids.add(eq_id)
                                qty = max(1, _to_int(eq.get("quantity_used")) or 1)
                                mins = _to_int(eq.get("minutes_used"))
                                eq_rows.append((trip_id, eq_id, qty, mins))
                            else:
                                logger.warning("Equipment ID %s not found, skipping", eq_id)
                    if eq_rows:
                        cur.executemany(
                            """
                            MERGE INTO trip_equipment AS target
                            USING (VALUES (%s, %s, %s, %s))
                            AS source(trip_id, equipment_id, quantity_used, minutes_used)
                            ON target.trip_id = source.trip_id
                            AND target.equipment_id = source.equipment_id
                            WHEN MATCHED THEN
                              UPDATE SET
                                quantity_used = source.quantity_used,
                                minutes_used = source.minutes_used
                            WHEN NOT MATCHED THEN
                              INSERT (trip_id, equipment_id, quantity_used, minutes_used)
                              VALUES (
                                source.trip_id, source.equipment_id,
                                source.quantity_used, source.minutes_used
                              )
                        """,
                            eq_rows,
                        )
            conn.commit()
            # Invalidate dashboard snapshot and last-km cache so UIs refresh immediately
            try:
                invalidate_prefix("dashboard:")
                invalidate_prefix(f"api:last_km:{vehicle_id}")
                invalidate_prefix(f"report:{vehicle_id}:")
            except Exception:
                # Don't fail the DB write if cache invalidation has issues
                pass
            return trip_id
        except Exception:
            conn.rollback()
            raise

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
            where_parts = ["t.deleted_at IS NULL"]
            params = []

            if vehicle_id:
                where_parts.append("t.vehicle_id = %s")
                params.append(vehicle_id)

            date_parts, date_params = build_date_where(okres, od, do_, alias="t")
            where_parts += date_parts
            params += date_params

            where_sql = f"WHERE {' AND '.join(where_parts)}" if where_parts else ""

            base_sql = f"""
                SELECT t.*, v.name AS vname FROM trips t
                JOIN vehicles v ON t.vehicle_id = v.id
                {where_sql}
                ORDER BY t.date DESC, t.created_at DESC
            """
            count_sql = (
                f"SELECT COUNT(*) AS count FROM trips t "
                f"JOIN vehicles v ON t.vehicle_id = v.id {where_sql}"
            )

            return paginate(conn, cur, count_sql, params, base_sql, params, page)
        finally:
            cur.close()

    def get_by_id(self, trip_id: int | str) -> dict | None:
        conn = get_db()
        cur = get_cursor(conn)
        try:
            cur.execute(
                """
                SELECT t.*, v.name AS vname
                FROM trips t
                JOIN vehicles v ON t.vehicle_id = v.id
                WHERE t.id = %s
                  AND t.deleted_at IS NULL
                LIMIT 1
            """,
                (trip_id,),
            )
            return cur.fetchone()
        finally:
            cur.close()

    def get_active_by_vehicle(self, vehicle_id: int | str) -> dict | None:
        conn = get_db()
        cur = get_cursor(conn)
        try:
            cur.execute(
                """
                SELECT id, vehicle_id, driver, date, time_start, odo_start
                FROM trips
                WHERE vehicle_id = %s
                  AND status = %s
                  AND deleted_at IS NULL
                ORDER BY id DESC
                LIMIT 1
                """,
                (vehicle_id, TripStatus.ACTIVE.value),
            )
            return cur.fetchone()
        finally:
            cur.close()

    def get_active_trips(self, vehicle_id: int | str | None = None) -> list[dict]:
        conn = get_db()
        cur = get_cursor(conn)
        try:
            params: list[object] = [TripStatus.ACTIVE.value]
            where = "t.status = %s AND t.deleted_at IS NULL"
            if vehicle_id not in (None, ""):
                where += " AND t.vehicle_id = %s"
                params.append(vehicle_id)
            cur.execute(
                f"""
                SELECT t.id, t.vehicle_id, t.driver, t.date, t.time_start,
                       t.odo_start, t.purpose, v.name AS vehicle_name
                FROM trips t
                JOIN vehicles v ON t.vehicle_id = v.id
                WHERE {where}
                ORDER BY t.id DESC
                """,
                tuple(params),
            )
            return cur.fetchall() or []
        finally:
            cur.close()

    def get_by_client_mutation_id(self, mutation_id: str | None) -> dict | None:
        if not mutation_id:
            return None
        conn = get_db()
        cur = get_cursor(conn)
        try:
            cur.execute(
                """
                SELECT id, vehicle_id, status, odo_start, odo_end, time_start, time_end
                FROM trips
                WHERE client_mutation_id = %s
                  AND deleted_at IS NULL
                LIMIT 1
                """,
                (mutation_id,),
            )
            return cur.fetchone()
        finally:
            cur.close()

    def finish(
        self,
        trip_id: int | str,
        odo_end: int | str | None,
        time_end: str | None,
    ) -> dict | None:
        resolved_trip_id = _to_int(trip_id)
        if resolved_trip_id is None:
            return None
        resolved_odo_end = _to_int(odo_end)
        conn = get_db()
        cur = get_cursor(conn)
        try:
            cur.execute(
                """
                UPDATE trips
                   SET odo_end = %s,
                       time_end = %s,
                       status = %s
                 WHERE id = %s
                   AND status = %s
                   AND deleted_at IS NULL
                RETURNING id, vehicle_id, date, driver, odo_start, odo_end,
                          time_start, time_end, status, added_by
                """,
                (
                    resolved_odo_end,
                    time_end,
                    TripStatus.COMPLETED.value,
                    resolved_trip_id,
                    TripStatus.ACTIVE.value,
                ),
            )
            row = cur.fetchone()
            conn.commit()
            if row:
                try:
                    invalidate_prefix("dashboard:")
                    invalidate_prefix(f"api:last_km:{row['vehicle_id']}")
                    invalidate_prefix(f"report:{row['vehicle_id']}:")
                except Exception:
                    pass
            return row
        except Exception:
            conn.rollback()
            raise
        finally:
            cur.close()

    def delete(
        self,
        trip_id: int | str,
        requester: str,
        *,
        is_admin: bool = False,
    ) -> None:
        conn = get_db()
        cur = get_cursor(conn)
        try:
            cur.execute(
                """
                SELECT id, vehicle_id, added_by
                FROM trips
                WHERE id = %s
                  AND deleted_at IS NULL
                LIMIT 1
                """,
                (trip_id,),
            )
            row = cur.fetchone()
            if not row:
                raise NotFoundError("Wyjazd nie istnieje.")
            if not is_admin and row.get("added_by") != requester:
                raise ForbiddenError("Brak uprawnień do usunięcia wyjazdu.")

            self.soft_delete("trips", trip_id, cur=cur)
            # Cascade soft-delete to trip_equipment
            cur.execute(
                """
                UPDATE trip_equipment
                SET deleted_at = CURRENT_TIMESTAMP
                WHERE trip_id = %s
                  AND deleted_at IS NULL
                """,
                (trip_id,),
            )
            conn.commit()
            try:
                invalidate_prefix("dashboard:")
                invalidate_prefix(f"api:last_km:{row['vehicle_id']}")
                invalidate_prefix(f"report:{row['vehicle_id']}:")
            except Exception:
                pass
        except Exception:
            conn.rollback()
            raise
        finally:
            cur.close()
