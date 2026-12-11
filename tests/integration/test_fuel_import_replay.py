from unittest.mock import MagicMock, patch

import psycopg2
import pytest

from backend.application import ImportFuelCommand, ImportFuelUseCase
from backend.infrastructure.repositories.fuel import FuelRepository

pytestmark = pytest.mark.integration

KEY = "it-replay-key-0001"
ROWS = [
    {"vehicle_id": "{vid}", "liters": "10", "driver": "Jan", "date": "2026-05-12"},
    {"vehicle_id": "{vid}", "liters": "20", "driver": "Jan", "date": "2026-05-13"},
]


def test_same_key_inserts_once_and_returns_the_first_result(pg_dsn):
    conn = psycopg2.connect(pg_dsn)
    with conn.cursor() as cur:
        cur.execute("INSERT INTO vehicles (name) VALUES ('IT import replay') RETURNING id")
        vid = cur.fetchone()[0]
    conn.commit()
    vehicle_repo = MagicMock()
    vehicle_repo.get_active.return_value = {"id": vid}
    use_case = ImportFuelUseCase(fuel_repo=FuelRepository(), vehicle_repo=vehicle_repo)
    rows = [{**r, "vehicle_id": str(vid)} for r in ROWS]
    cmd = ImportFuelCommand(rows=rows, added_by="it-user", import_key=KEY)

    try:
        with (
            patch("backend.infrastructure.repositories.fuel.get_db", return_value=conn),
            patch("backend.infrastructure.repositories.fuel.invalidate_prefix"),
            patch("backend.infrastructure.repositories.fuel.invalidate_tags"),
        ):
            first = use_case.run(cmd)
            second = use_case.run(cmd)
            other_key = use_case.run(
                ImportFuelCommand(rows=rows, added_by="it-user", import_key="it-replay-key-0002")
            )

        with conn.cursor() as cur:
            cur.execute("SELECT count(*) FROM fuel WHERE vehicle_id = %s", (vid,))
            total = cur.fetchone()[0]
        assert (first.imported, first.skipped, first.replayed) == (2, 0, False)
        assert (second.imported, second.skipped, second.replayed) == (2, 0, True)
        assert other_key.replayed is False
        assert total == 4  # first import + a genuinely new key, never the replay

        # The vehicle is no longer eligible: the same key still gets the receipt,
        # while a new key is judged on the current vehicles (nothing imported).
        vehicle_repo.get_active.return_value = None
        with (
            patch("backend.infrastructure.repositories.fuel.get_db", return_value=conn),
            patch("backend.infrastructure.repositories.fuel.invalidate_prefix"),
            patch("backend.infrastructure.repositories.fuel.invalidate_tags"),
        ):
            retry = use_case.run(cmd)
            fresh = use_case.run(
                ImportFuelCommand(rows=rows, added_by="it-user", import_key="it-replay-key-0003")
            )
        assert (retry.imported, retry.skipped, retry.replayed) == (2, 0, True)
        assert (fresh.imported, fresh.replayed) == (0, False)
    finally:
        conn.rollback()
        with conn.cursor() as cur:
            cur.execute("DELETE FROM fuel WHERE vehicle_id = %s", (vid,))
            cur.execute("DELETE FROM vehicles WHERE id = %s", (vid,))
            cur.execute("DELETE FROM audit_log WHERE username = 'it-user'")
        conn.commit()
        conn.close()
