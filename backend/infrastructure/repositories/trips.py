from __future__ import annotations

from backend.db import get_cursor, get_db
from backend.domain.exceptions import ForbiddenError, NotFoundError, ValidationError
from backend.domain.trips import TripStatus
from backend.helpers import (
    build_date_where,
    paginate,
    parse_positive_int,
)
from backend.infrastructure.repositories.base import BaseRepository, _to_int
from backend.infrastructure.repositories.protocols import TripRepositoryProtocol
from backend.services.cache_service import invalidate_prefix, invalidate_tags


class TripRepository(BaseRepository, TripRepositoryProtocol):
    @staticmethod
    def _build_equipment_rows(cur, trip_id, vehicle_id, equipment_used):
        eq_rows: list[tuple] = []
        seen = set()
        for eq in equipment_used:
            eq_id = _to_int(eq.get("equipment_id"))
            if not eq_id or eq_id in seen:
                raise ValidationError("Każdą pozycję sprzętu można wskazać tylko raz.")
            seen.add(eq_id)
            cur.execute(
                """
                SELECT id, vehicle_id, name, category, unit, quantity,
                       active, track_runtime
                FROM equipment
                WHERE id = %s
                """,
                (eq_id,),
            )
            eq_row = cur.fetchone()
            if not eq_row or not eq_row.get("active"):
                raise ValidationError(f"Sprzęt nr {eq_id} nie jest dostępny. Sprawdź ewidencję.")
            if _to_int(eq_row.get("vehicle_id")) != vehicle_id:
                raise ValidationError(f"Sprzęt nr {eq_id} nie jest przypisany do tego pojazdu.")

            qty = _to_int(eq.get("quantity_used"))
            if qty is None or qty <= 0:
                qty = 1
            available = _to_int(eq_row.get("quantity"))
            if available is not None and available > 0 and qty > available:
                raise ValidationError(f"Ilość sprzętu nr {eq_id} przekracza stan ewidencji.")

            track_runtime = bool(eq_row.get("track_runtime"))
            mins = _to_int(eq.get("minutes_used"))
            if track_runtime and (mins is None or mins <= 0):
                raise ValidationError(f"Podaj czas pracy sprzętu nr {eq_id}.")
            if not track_runtime:
                mins = None

            eq_rows.append(
                (
                    trip_id,
                    eq_id,
                    qty,
                    mins,
                    eq_row.get("name"),
                    eq_row.get("category"),
                    eq_row.get("unit"),
                    track_runtime,
                )
            )
        return eq_rows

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
                    eq_rows = self._build_equipment_rows(cur, trip_id, vehicle_id, equipment_used)
                    if eq_rows:
                        cur.executemany(
                            """
                            INSERT INTO trip_equipment
                                (trip_id, equipment_id, quantity_used, minutes_used,
                                 equipment_name, equipment_category, equipment_unit,
                                 equipment_track_runtime)
                            VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                            ON CONFLICT (trip_id, equipment_id) DO UPDATE SET
                                quantity_used = EXCLUDED.quantity_used,
                                minutes_used = EXCLUDED.minutes_used
                            """,
                            eq_rows,
                        )
            conn.commit()
            # Invalidate dashboard snapshot, tagged dashboard reads and last-km cache
            # so UIs refresh immediately.
            try:
                invalidate_prefix("dashboard:")
                invalidate_tags(["dashboard"])
                invalidate_prefix(f"api:last_km:{vehicle_id}")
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

            vehicle_id_int = _to_int(vehicle_id)
            if vehicle_id_int is not None:
                where_parts.append("t.vehicle_id = %s")
                params.append(vehicle_id_int)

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
                SELECT id, vehicle_id, status, added_by, deleted_at,
                       odo_start, odo_end, time_start, time_end
                FROM trips
                WHERE client_mutation_id = %s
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
        *,
        equipment_used: list[dict] | None = None,
        mutation_digest: str | None = None,
        notes: str | None = None,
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
                       status = %s,
                       finish_mutation_digest = %s,
                       notes = COALESCE(%s, notes)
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
                    mutation_digest,
                    notes,
                    resolved_trip_id,
                    TripStatus.ACTIVE.value,
                ),
            )
            row = cur.fetchone()
            if row and equipment_used:
                eq_rows = self._build_equipment_rows(
                    cur,
                    resolved_trip_id,
                    row["vehicle_id"],
                    equipment_used,
                )
                if eq_rows:
                    cur.executemany(
                        """
                        INSERT INTO trip_equipment
                            (trip_id, equipment_id, quantity_used, minutes_used,
                             equipment_name, equipment_category, equipment_unit,
                             equipment_track_runtime)
                        VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                        ON CONFLICT (trip_id, equipment_id) DO UPDATE SET
                            quantity_used = EXCLUDED.quantity_used,
                            minutes_used = EXCLUDED.minutes_used,
                            deleted_at = NULL
                        """,
                        eq_rows,
                    )
            conn.commit()
            if row:
                try:
                    invalidate_prefix("dashboard:")
                    invalidate_tags(["dashboard"])
                    invalidate_prefix(f"api:last_km:{row['vehicle_id']}")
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
                invalidate_tags(["dashboard"])
                invalidate_prefix(f"api:last_km:{row['vehicle_id']}")
            except Exception:
                pass
        except Exception:
            conn.rollback()
            raise
        finally:
            cur.close()
