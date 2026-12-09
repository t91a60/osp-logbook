"""Lifecycle and history preservation against disposable PostgreSQL only."""

from pathlib import Path
from uuid import uuid4

import pytest
import sqlalchemy as sa
from alembic.config import Config
from alembic.migration import MigrationContext
from alembic.operations import Operations
from alembic.script import ScriptDirectory
from sqlalchemy.exc import IntegrityError

pytestmark = pytest.mark.integration
ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture
def lifecycle_db(pg_dsn):
    engine = sa.create_engine(pg_dsn)
    # The schema, fixtures and all DDL are rolled back; no shared tables are changed.
    with engine.connect() as connection:
        transaction = connection.begin()
        try:
            schema = "lifecycle_" + uuid4().hex
            connection.exec_driver_sql(f'CREATE SCHEMA "{schema}"')
            connection.exec_driver_sql(f'SET LOCAL search_path TO "{schema}", public')
            connection.exec_driver_sql((ROOT / "schema.sql").read_text(encoding="utf-8"))
            yield connection
        finally:
            transaction.rollback()
    engine.dispose()


def migration_module():
    config = Config()
    config.set_main_option("script_location", str(ROOT / "backend" / "alembic"))
    revision = ScriptDirectory.from_config(config).get_revision("20261006_0006")
    assert revision is not None
    return revision.module


def test_migration_preserves_all_legacy_data_and_equipment(lifecycle_db):
    conn = lifecycle_db
    # Recreate the pre-P0.1 schema from a fresh, private schema snapshot.
    columns = sa.inspect(conn).get_columns("trips")
    if any(column["name"] == "status" for column in columns):
        conn.exec_driver_sql("ALTER TABLE trips DROP COLUMN status")
    vehicle_id = conn.exec_driver_sql(
        "INSERT INTO vehicles (name) VALUES ('Test vehicle') RETURNING id"
    ).scalar_one()
    trip_ids = []
    for odo_start, odo_end, time_end, deleted_at in [
        (100, 110, "12:00", None),
        (None, None, None, None),
        (100, None, None, "2026-05-02"),
    ]:
        trip_ids.append(
            conn.execute(
                sa.text(
                    "INSERT INTO trips (vehicle_id, date, driver, odo_start, odo_end, "
                    "purpose, time_end, deleted_at) "
                    "VALUES (:vid, '2026-05-01', 'Jan', :start, :end, "
                    "'Akcja', :time_end, :deleted) "
                    "RETURNING id"
                ),
                dict(
                    vid=vehicle_id,
                    start=odo_start,
                    end=odo_end,
                    time_end=time_end,
                    deleted=deleted_at,
                ),
            ).scalar_one()
        )
    equipment_id = conn.execute(
        sa.text("INSERT INTO equipment (vehicle_id, name) VALUES (:vid, 'Pompa') RETURNING id"),
        {"vid": vehicle_id},
    ).scalar_one()
    conn.execute(
        sa.text(
            "INSERT INTO trip_equipment (trip_id, equipment_id, minutes_used) "
            "VALUES (:tid, :eid, 20)"
        ),
        {"tid": trip_ids[0], "eid": equipment_id},
    )
    before_trips = conn.exec_driver_sql("SELECT * FROM trips ORDER BY id").mappings().all()
    before_equipment = conn.exec_driver_sql("SELECT * FROM trip_equipment").mappings().all()

    with Operations.context(MigrationContext.configure(conn)):
        migration_module().upgrade()

    after = conn.exec_driver_sql("SELECT * FROM trips ORDER BY id").mappings().all()
    assert [row["status"] for row in after] == ["COMPLETED"] * 3
    assert [{k: v for k, v in row.items() if k != "status"} for row in after] == before_trips
    assert conn.exec_driver_sql("SELECT * FROM trip_equipment").mappings().all() == before_equipment


@pytest.mark.parametrize("status", ["ACTIVE", "COMPLETED"])
def test_fresh_schema_round_trips_trip_status(lifecycle_db, status):
    conn = lifecycle_db
    vehicle_id = conn.exec_driver_sql(
        "INSERT INTO vehicles (name) VALUES ('Test vehicle') RETURNING id"
    ).scalar_one()
    trip_id = conn.execute(
        sa.text(
            "INSERT INTO trips (vehicle_id, date, driver, purpose, status) "
            "VALUES (:vid, '2026-05-01', 'Jan', 'Akcja', :status) RETURNING id"
        ),
        {"vid": vehicle_id, "status": status},
    ).scalar_one()
    assert (
        conn.execute(
            sa.text("SELECT status FROM trips WHERE id = :id"), {"id": trip_id}
        ).scalar_one()
        == status
    )


@pytest.mark.parametrize("status", [None, "UNKNOWN", "active"])
def test_database_rejects_invalid_status(lifecycle_db, status):
    conn = lifecycle_db
    vehicle_id = conn.exec_driver_sql(
        "INSERT INTO vehicles (name) VALUES ('Test vehicle') RETURNING id"
    ).scalar_one()
    with pytest.raises(IntegrityError), conn.begin_nested():
        conn.execute(
            sa.text(
                "INSERT INTO trips (vehicle_id, date, driver, purpose, status) "
                "VALUES (:vid, '2026-05-01', 'Jan', 'Akcja', :status)"
            ),
            {"vid": vehicle_id, "status": status},
        )


def test_unique_index_allows_only_one_active_trip_per_vehicle(lifecycle_db):
    conn = lifecycle_db
    vehicle_id = conn.exec_driver_sql(
        "INSERT INTO vehicles (name) VALUES ('Test vehicle') RETURNING id"
    ).scalar_one()

    def insert(status="ACTIVE"):
        return conn.execute(
            sa.text(
                "INSERT INTO trips (vehicle_id, date, driver, purpose, status) "
                "VALUES (:vid, '2026-05-01', 'Jan', 'Akcja', :status) RETURNING id"
            ),
            {"vid": vehicle_id, "status": status},
        ).scalar_one()

    first = insert()
    with pytest.raises(IntegrityError), conn.begin_nested():
        insert()

    conn.execute(
        sa.text("UPDATE trips SET status = 'COMPLETED' WHERE id = :id"),
        {"id": first},
    )
    second = insert()
    assert second != first

    with pytest.raises(IntegrityError), conn.begin_nested():
        insert()

    conn.execute(
        sa.text("UPDATE trips SET deleted_at = CURRENT_TIMESTAMP WHERE id = :id"),
        {"id": second},
    )
    insert()


def test_finish_trip_updates_same_record_and_is_race_safe(lifecycle_db):
    conn = lifecycle_db
    vehicle_id = conn.exec_driver_sql(
        "INSERT INTO vehicles (name) VALUES ('Test vehicle') RETURNING id"
    ).scalar_one()
    trip_id = conn.execute(
        sa.text(
            "INSERT INTO trips (vehicle_id, date, driver, odo_start, purpose, status) "
            "VALUES (:vid, '2026-05-01', 'Jan', 1000, 'Akcja', 'ACTIVE') RETURNING id"
        ),
        {"vid": vehicle_id},
    ).scalar_one()

    first = conn.execute(
        sa.text(
            "UPDATE trips SET odo_end = :odo, time_end = :time, status = 'COMPLETED' "
            "WHERE id = :id AND status = 'ACTIVE' AND deleted_at IS NULL "
            "RETURNING id, status"
        ),
        {"id": trip_id, "odo": 1010, "time": "09:15"},
    ).fetchone()
    assert first is not None
    assert first.status == "COMPLETED"

    second = conn.execute(
        sa.text(
            "UPDATE trips SET odo_end = :odo, time_end = :time, status = 'COMPLETED' "
            "WHERE id = :id AND status = 'ACTIVE' AND deleted_at IS NULL "
            "RETURNING id"
        ),
        {"id": trip_id, "odo": 1020, "time": "09:30"},
    ).fetchone()
    assert second is None

    row = conn.execute(
        sa.text("SELECT status, odo_end, time_end FROM trips WHERE id = :id"),
        {"id": trip_id},
    ).fetchone()
    assert row.status == "COMPLETED"
    assert row.odo_end == 1010
    assert row.time_end == "09:15"

    with pytest.raises(IntegrityError), conn.begin_nested():
        conn.execute(
            sa.text("UPDATE trips SET odo_end = 999 WHERE id = :id"),
            {"id": trip_id},
        )
