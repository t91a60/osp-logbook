"""Editing a fuel entry accepts any positive liters value, however small."""

from unittest.mock import MagicMock, patch

import psycopg2
import pytest

from backend.application.fuel import EditFuelCommand, EditFuelUseCase
from backend.domain.exceptions import ValidationError
from backend.infrastructure.repositories.fuel import FuelRepository

pytestmark = pytest.mark.integration


def _seed(conn):
    with conn.cursor() as cur:
        cur.execute("INSERT INTO vehicles (name) VALUES ('IT edit liters') RETURNING id")
        vid = cur.fetchone()[0]
        cur.execute(
            "INSERT INTO fuel (vehicle_id, date, driver, liters, added_by)"
            " VALUES (%s, '2026-05-12', 'Jan', 10, 'testuser') RETURNING id",
            (vid,),
        )
        eid = cur.fetchone()[0]
    conn.commit()
    return vid, eid


def _edit(conn, eid, vid, liters):
    vehicle_repo = MagicMock()
    vehicle_repo.get_active.return_value = {"id": vid}
    use_case = EditFuelUseCase(fuel_repo=FuelRepository(), vehicle_repo=vehicle_repo)
    cmd = EditFuelCommand(
        entry_id=eid,
        vehicle_id=vid,
        date_val="2026-05-12",
        driver="Jan",
        odometer=None,
        liters=liters,
        cost=None,
        notes="zmienione uwagi",
        requester="testuser",
        is_admin=False,
    )
    with (
        patch("backend.infrastructure.repositories.fuel.get_db", return_value=conn),
        patch("backend.infrastructure.repositories.fuel.invalidate_prefix"),
        patch("backend.infrastructure.repositories.fuel.invalidate_tags"),
        patch("backend.application.fuel.AuditService.log"),
    ):
        use_case.execute_instance(cmd)


def _row(conn, eid):
    conn.rollback()
    with conn.cursor() as cur:
        cur.execute("SELECT liters, notes FROM fuel WHERE id = %s", (eid,))
        return cur.fetchone()


def _cleanup(conn, vid):
    conn.rollback()
    with conn.cursor() as cur:
        cur.execute("DELETE FROM fuel WHERE vehicle_id = %s", (vid,))
        cur.execute("DELETE FROM vehicles WHERE id = %s", (vid,))
    conn.commit()
    conn.close()


def test_small_positive_liters_are_saved_unchanged(pg_dsn):
    conn = psycopg2.connect(pg_dsn)
    vid, eid = _seed(conn)
    try:
        _edit(conn, eid, vid, "0.0001")
        liters, notes = _row(conn, eid)
        assert liters == pytest.approx(0.0001, rel=1e-6)
        assert notes == "zmienione uwagi"
    finally:
        _cleanup(conn, vid)


@pytest.mark.parametrize("bad", ["0", "-1"])
def test_zero_or_negative_liters_get_a_polish_error(pg_dsn, bad):
    conn = psycopg2.connect(pg_dsn)
    vid, eid = _seed(conn)
    try:
        with pytest.raises(ValidationError, match="Litry muszą być większe od zera."):
            _edit(conn, eid, vid, bad)
        liters, notes = _row(conn, eid)
        assert liters == pytest.approx(10)
        assert notes == ""
    finally:
        _cleanup(conn, vid)
