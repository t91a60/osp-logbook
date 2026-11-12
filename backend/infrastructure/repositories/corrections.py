from __future__ import annotations

import logging

import psycopg2.extras

from backend.db import get_cursor, get_db
from backend.domain.exceptions import ForbiddenError, NotFoundError, ValidationError
from backend.services.audit_service import AuditService

logger = logging.getLogger(__name__)


class CorrectionRepository:
    def apply_trip_odo_correction(
        self,
        trip_id: int,
        new_odo_end: int,
        reason: str,
        actor: str,
        *,
        is_admin: bool = False,
    ) -> dict:
        conn = get_db()
        cur = get_cursor(conn)
        try:
            cur.execute(
                """
                SELECT id, vehicle_id, odo_start, odo_end, added_by, status
                FROM trips
                WHERE id = %s AND deleted_at IS NULL
                LIMIT 1
                """,
                (trip_id,),
            )
            trip = cur.fetchone()
            if not trip:
                raise NotFoundError("Nie znaleziono wyjazdu.")
            if not is_admin and trip.get("added_by") != actor:
                raise ForbiddenError("Brak uprawnien do korekty wyjazdu.")
            if str(trip.get("status")) != "COMPLETED":
                raise ValidationError("Korekta dotyczy tylko zakonczonych wyjazdow.")
            odo_start = trip.get("odo_start")
            if odo_start is not None and new_odo_end < odo_start:
                raise ValidationError("Km koniec nie moze byc mniejszy niz km start.")

            old_values = {"odo_end": trip.get("odo_end")}
            new_values = {"odo_end": new_odo_end}

            cur.execute(
                "UPDATE trips SET odo_end = %s WHERE id = %s",
                (new_odo_end, trip_id),
            )
            cur.execute(
                """
                INSERT INTO corrections
                    (target_type, target_id, actor, reason, old_values, new_values)
                VALUES (%s, %s, %s, %s, %s, %s)
                """,
                (
                    "trip",
                    trip_id,
                    actor,
                    reason,
                    psycopg2.extras.Json(old_values),  # type: ignore[attr-defined]
                    psycopg2.extras.Json(new_values),  # type: ignore[attr-defined]
                ),
            )
            AuditService.log(
                "Korekta",
                "Wyjazd",
                f"ID: {trip_id}, odo_end: {trip.get('odo_end')} -> {new_odo_end}, powod: {reason}",
                username=actor,
                cur=cur,
            )
            conn.commit()
            return {"trip_id": trip_id, "old": old_values, "new": new_values}
        except Exception:
            conn.rollback()
            raise
        finally:
            cur.close()
