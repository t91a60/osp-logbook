import uuid

import psycopg2.extras
import pytest
import sqlalchemy as sa

from backend.infrastructure.repositories.corrections import CorrectionRepository
from backend.services import audit_service

pytestmark = pytest.mark.integration


@pytest.fixture
def correction_db(pg_dsn):
    engine = sa.create_engine(pg_dsn)
    with engine.connect() as connection:
        transaction = connection.begin()
        try:
            schema = "correction_" + uuid.uuid4().hex
            connection.exec_driver_sql(f'CREATE SCHEMA "{schema}"')
            connection.exec_driver_sql(f'SET LOCAL search_path TO "{schema}", public')
            from pathlib import Path

            ROOT = Path(__file__).resolve().parents[2]
            connection.exec_driver_sql((ROOT / "schema.sql").read_text(encoding="utf-8"))
            # Commit setup so repository rollback does not undo fixtures.
            transaction.commit()
            transaction = connection.begin()
            yield connection, schema
        finally:
            transaction.rollback()
    engine.dispose()


def test_correction_rollback_on_audit_failure(correction_db, monkeypatch):
    conn, schema = correction_db
    vehicle_id = conn.exec_driver_sql(
        "INSERT INTO vehicles (name) VALUES ('Test vehicle') RETURNING id"
    ).scalar_one()
    trip_id = conn.execute(
        sa.text(
            "INSERT INTO trips (vehicle_id, date, driver, odo_start, odo_end, purpose, status) "
            "VALUES (:vid, '2026-05-01', 'Jan', 1000, 1010, 'Akcja', 'COMPLETED') RETURNING id"
        ),
        {"vid": vehicle_id},
    ).scalar_one()
    conn.commit()

    def boom(*args, **kwargs):
        raise RuntimeError("audit boom")

    monkeypatch.setattr(audit_service.AuditService, "log", boom)

    repo = CorrectionRepository()

    from unittest.mock import patch

    with (
        patch("backend.db.get_db", return_value=conn),
        patch(
            "backend.db.get_cursor",
            side_effect=lambda c: c.cursor(cursor_factory=psycopg2.extras.RealDictCursor),
        ),
        pytest.raises(RuntimeError),
    ):
        repo.apply_trip_odo_correction(
            trip_id=trip_id,
            new_odo_end=1020,
            reason="test",
            actor="admin",
            is_admin=True,
        )
    row = conn.execute(
        sa.text("SELECT odo_end FROM trips WHERE id = :id"), {"id": trip_id}
    ).fetchone()
    assert row.odo_end == 1010

    count = conn.execute(
        sa.text("SELECT COUNT(*) FROM corrections WHERE target_id = :id"), {"id": trip_id}
    ).scalar_one()
    assert count == 0
