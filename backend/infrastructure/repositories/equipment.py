from __future__ import annotations

from typing import Any

from backend.db import get_cursor, get_db
from backend.infrastructure.repositories.base import BaseRepository
from backend.infrastructure.repositories.protocols import EquipmentRepositoryProtocol


class EquipmentRepository(BaseRepository, EquipmentRepositoryProtocol):
    def list(self, vehicle_id: int | str | None = None) -> list[dict[str, Any]]:
        conn = get_db()
        cur = get_cursor(conn)
        try:
            params: list[Any] = []
            sql = """
                SELECT e.*, v.name AS vname
                FROM equipment e
                JOIN vehicles v ON e.vehicle_id = v.id
            """
            if vehicle_id not in (None, ""):
                sql += " WHERE e.vehicle_id = %s"
                params.append(vehicle_id)
            sql += " ORDER BY v.name, e.category, e.name"
            cur.execute(sql, params)
            return cur.fetchall() or []
        finally:
            cur.close()

    def get_by_id(self, equipment_id: int | str) -> dict | None:
        conn = get_db()
        cur = get_cursor(conn)
        try:
            cur.execute(
                """
                SELECT e.*, v.name AS vname
                FROM equipment e
                JOIN vehicles v ON e.vehicle_id = v.id
                WHERE e.id = %s
                """,
                (equipment_id,),
            )
            return cur.fetchone()
        finally:
            cur.close()

    def add(self, **fields: Any) -> int:
        conn = get_db()
        cur = get_cursor(conn)
        try:
            cur.execute(
                """
                INSERT INTO equipment (vehicle_id, name, quantity, unit, category, notes,
                                      track_runtime, active)
                VALUES (%s, %s, %s, %s, %s, %s, %s, TRUE)
                RETURNING id
                """,
                (
                    fields.get("vehicle_id"),
                    fields.get("name"),
                    fields.get("quantity", 1),
                    fields.get("unit", "szt"),
                    fields.get("category", "Pozostale"),
                    fields.get("notes", ""),
                    bool(fields.get("track_runtime", False)),
                ),
            )
            row = cur.fetchone()
            conn.commit()
            if not row:
                raise RuntimeError("Nie udalo sie dodac sprzetu.")
            return int(row["id"])
        except Exception:
            conn.rollback()
            raise
        finally:
            cur.close()

    def update(self, equipment_id: int | str, **fields: Any) -> None:
        conn = get_db()
        cur = get_cursor(conn)
        try:
            cur.execute(
                """
                UPDATE equipment
                   SET name = %s, quantity = %s, unit = %s, category = %s,
                       notes = %s, track_runtime = %s
                 WHERE id = %s
                """,
                (
                    fields.get("name"),
                    fields.get("quantity", 1),
                    fields.get("unit", "szt"),
                    fields.get("category", "Pozostale"),
                    fields.get("notes", ""),
                    bool(fields.get("track_runtime", False)),
                    equipment_id,
                ),
            )
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            cur.close()

    def retire(self, equipment_id: int | str) -> None:
        conn = get_db()
        cur = get_cursor(conn)
        try:
            cur.execute(
                "UPDATE equipment SET active = FALSE, retired_at = CURRENT_TIMESTAMP WHERE id = %s",
                (equipment_id,),
            )
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            cur.close()

    def active_for_vehicle(self, vehicle_id: int | str) -> list[dict[str, Any]]:
        conn = get_db()
        cur = get_cursor(conn)
        try:
            cur.execute(
                """
                SELECT id, name, quantity, unit, category, track_runtime
                FROM equipment
                WHERE vehicle_id = %s AND active = TRUE
                ORDER BY category, name
                """,
                (vehicle_id,),
            )
            return cur.fetchall() or []
        finally:
            cur.close()
