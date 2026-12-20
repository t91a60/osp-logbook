from __future__ import annotations

from datetime import date, timedelta
from threading import Lock
from typing import Any

from backend.db import get_cursor, get_db
from backend.domain.exceptions import ForbiddenError, NotFoundError
from backend.helpers import normalize_iso_date
from backend.infrastructure.repositories.base import BaseRepository
from backend.infrastructure.repositories.protocols import VehicleRepositoryProtocol

_vehicles_has_active_column: bool | None = None
_vehicle_schema_lock = Lock()


class VehicleRepository(BaseRepository, VehicleRepositoryProtocol):
    def get_all(self) -> list[dict[str, Any]]:
        """All vehicles ordered by name (active ones only)."""
        conn = get_db()
        cur = get_cursor(conn)
        try:
            cur.execute(
                """
                SELECT *
                FROM vehicles
                WHERE active = TRUE
                ORDER BY name
                """
            )
            return cur.fetchall()
        finally:
            cur.close()

    def get_retired(self) -> list[dict[str, Any]]:
        """All retired (inactive) vehicles ordered by name."""
        conn = get_db()
        cur = get_cursor(conn)
        try:
            cur.execute(
                """
                SELECT *
                FROM vehicles
                WHERE active = FALSE
                ORDER BY name
                """
            )
            return cur.fetchall()
        finally:
            cur.close()

    def get_active(self, vehicle_id: str | int | None) -> dict | None:
        """Return vehicle row if it exists and is active, else None."""
        if vehicle_id is None or vehicle_id == "":
            return None
        try:
            vid = int(vehicle_id)
        except (TypeError, ValueError):
            return None
        if vid <= 0:
            return None

        conn = get_db()
        cur = get_cursor(conn)
        try:
            cur.execute(
                """
                SELECT *
                FROM vehicles
                WHERE id = %s
                  AND active = TRUE
                LIMIT 1
                """,
                (vid,),
            )
            return cur.fetchone()
        finally:
            cur.close()

    def get_by_id(self, vid: int) -> dict | None:
        """Return vehicle row by PK regardless of active status, or None."""
        conn = get_db()
        cur = get_cursor(conn)
        try:
            cur.execute("SELECT * FROM vehicles WHERE id = %s LIMIT 1", (vid,))
            return cur.fetchone()
        finally:
            cur.close()

    def get_last_km(self, vid: int) -> tuple[int | None, str | None]:
        """Return (km, date_str) for the most recent odometer reading."""
        conn = get_db()
        cur = get_cursor(conn)
        try:
            cur.execute(
                """
                SELECT km, dt
                FROM (
                    SELECT odo_end AS km, date AS dt, created_at
                    FROM trips
                    WHERE vehicle_id = %s AND odo_end IS NOT NULL AND deleted_at IS NULL
                    UNION ALL
                    SELECT odometer AS km, date AS dt, created_at
                    FROM fuel
                    WHERE vehicle_id = %s AND odometer IS NOT NULL AND deleted_at IS NULL
                ) readings
                ORDER BY dt DESC NULLS LAST, created_at DESC NULLS LAST
                LIMIT 1
                """,
                (vid, vid),
            )
            row = cur.fetchone()
        finally:
            cur.close()

        if row and row["km"] is not None:
            return row["km"], normalize_iso_date(row["dt"])
        return None, None

    def get_recent_drivers(self, days: int = 90) -> list[str]:
        """Return distinct driver names from the last *days* days."""
        cutoff = (date.today() - timedelta(days=days)).isoformat()
        conn = get_db()
        cur = get_cursor(conn)
        try:
            cur.execute(
                """
                SELECT DISTINCT driver FROM (
                    SELECT driver FROM trips WHERE date >= %s AND deleted_at IS NULL
                    UNION
                    SELECT driver FROM fuel WHERE date >= %s AND deleted_at IS NULL
                ) ORDER BY driver ASC
                """,
                (cutoff, cutoff),
            )
            rows = cur.fetchall()
        finally:
            cur.close()
        return [r["driver"] for r in rows]

    def add(self, name: str, plate: str, type_: str) -> None:
        """Insert a new vehicle."""
        conn = get_db()
        try:
            with get_cursor(conn) as cur:
                cur.execute(
                    "INSERT INTO vehicles (name, plate, type, active) VALUES (%s, %s, %s, TRUE)",
                    (name, plate, type_),
                )
            conn.commit()
        except Exception:
            conn.rollback()
            raise

    def update(self, vid: int, name: str, plate: str, type_: str) -> None:
        """Update an existing vehicle."""
        conn = get_db()
        try:
            with get_cursor(conn) as cur:
                cur.execute(
                    "UPDATE vehicles SET name=%s, plate=%s, type=%s WHERE id=%s",
                    (name, plate, type_, vid),
                )
            conn.commit()
        except Exception:
            conn.rollback()
            raise

    def retire(self, vid: int) -> None:
        """Soft-delete a vehicle (set active = FALSE).
        Raises NotFoundError if the vehicle does not exist.
        Raises ForbiddenError if the vehicle has an ACTIVE trip.
        """
        conn = get_db()
        cur = get_cursor(conn)
        try:
            cur.execute("SELECT id FROM vehicles WHERE id = %s", (vid,))
            if not cur.fetchone():
                raise NotFoundError("Pojazd nie istnieje.")

            cur.execute(
                "SELECT COUNT(*) FROM trips WHERE vehicle_id = %s "
                "AND status = 'ACTIVE' AND deleted_at IS NULL",
                (vid,),
            )
            row = cur.fetchone()
            if row is not None and row["count"] > 0:
                raise ForbiddenError(
                    "Nie można wycofać pojazdu — ma aktywny wyjazd. Zakończ go najpierw."
                )

            cur.execute(
                "UPDATE vehicles SET active = FALSE, retired_at = CURRENT_TIMESTAMP WHERE id = %s",
                (vid,),
            )
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            cur.close()

    def restore(self, vid: int) -> None:
        """Restore a retired vehicle (set active = TRUE).
        Raises NotFoundError if the vehicle does not exist.
        """
        conn = get_db()
        cur = get_cursor(conn)
        try:
            cur.execute("SELECT id FROM vehicles WHERE id = %s", (vid,))
            if not cur.fetchone():
                raise NotFoundError("Pojazd nie istnieje.")

            cur.execute(
                "UPDATE vehicles SET active = TRUE, retired_at = NULL WHERE id = %s",
                (vid,),
            )
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            cur.close()

    def delete(self, vid: int) -> None:
        """Soft-delete a vehicle (set active = FALSE).
        Raises NotFoundError if the vehicle does not exist.
        Raises ForbiddenError if the vehicle has an ACTIVE trip.
        """
        self.retire(vid)

    def has_linked_rows(self, vid: int) -> bool:
        """Returns True if vehicle has trips, fuel, or maintenance rows."""
        conn = get_db()
        cur = get_cursor(conn)
        try:
            cur.execute(
                "SELECT (SELECT COUNT(*) FROM trips WHERE vehicle_id = %s "
                "AND deleted_at IS NULL) + "
                "       (SELECT COUNT(*) FROM fuel WHERE vehicle_id = %s AND deleted_at IS NULL) + "
                "       (SELECT COUNT(*) FROM maintenance WHERE vehicle_id = %s "
                "AND deleted_at IS NULL) AS count",
                (vid, vid, vid),
            )
            row = cur.fetchone()
            return row is not None and row["count"] > 0
        finally:
            cur.close()
