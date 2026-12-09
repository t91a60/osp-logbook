from contextlib import closing
from pathlib import Path
from uuid import uuid4

import psycopg2
import pytest
from alembic import command
from alembic.config import Config
from psycopg2.extras import RealDictCursor
from sqlalchemy.exc import IntegrityError
from werkzeug.datastructures import MultiDict
from werkzeug.security import check_password_hash

from app import create_app
from backend import db
from backend.config import DevelopmentConfig
from backend.infrastructure.repositories.report import ReportRepository

pytestmark = pytest.mark.integration
ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture
def isolated_database(pg_dsn, redis_url, monkeypatch):
    name = "startup_" + uuid4().hex
    with closing(psycopg2.connect(pg_dsn)) as admin:
        admin.autocommit = True
        with admin.cursor() as cur:
            # The identifier is generated solely from UUID hex, never external input.
            cur.execute(f'CREATE DATABASE "{name}"')
    dsn = pg_dsn.rsplit("/", 1)[0] + "/" + name + "?sslmode=disable"
    monkeypatch.setenv("DATABASE_URL", dsn)
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("FLASK_ENV", "development")
    monkeypatch.setenv("BOOTSTRAP_ADMIN_PASSWORD", "test-startup-password")
    monkeypatch.setenv("BOOTSTRAP_ADMIN_USERNAME", "admin")
    monkeypatch.setenv("BOOTSTRAP_ADMIN_FORCE_RESET", "0")
    monkeypatch.setenv("RATELIMIT_STORAGE_URI", redis_url)
    monkeypatch.setattr(db, "_db_pool", None)
    try:
        yield dsn
    finally:
        if db._db_pool is not None:
            db._db_pool.closeall()
    # All databases are disposable and disappear with the test container.


def start_application(dsn):
    class StartupConfig(DevelopmentConfig):
        DATABASE_URL = dsn
        SECRET_KEY = "test-database-startup-synthetic-only-2026"
        TESTING = False
        RATELIMIT_ENABLED = False

    application = create_app(StartupConfig)
    assert application.test_client().get("/health").status_code == 200
    return application


def rows(dsn, statement):
    with psycopg2.connect(dsn) as conn, conn.cursor() as cur:
        cur.execute(statement)
        return cur.fetchall()


def schema_contract(dsn):
    return {
        "columns": rows(
            dsn,
            """
            SELECT table_name, column_name, data_type, is_nullable, column_default
            FROM information_schema.columns
            WHERE table_schema = 'public' AND table_name <> 'alembic_version'
            ORDER BY table_name, column_name
        """,
        ),
        "constraints": rows(
            dsn,
            """
            SELECT c.relname, con.conname, pg_get_constraintdef(con.oid)
            FROM pg_constraint con JOIN pg_class c ON c.oid = con.conrelid
            JOIN pg_namespace n ON n.oid = c.relnamespace
            WHERE n.nspname = 'public' AND c.relname <> 'alembic_version'
            ORDER BY c.relname, con.conname
        """,
        ),
        "indexes": rows(
            dsn,
            """
            SELECT tablename, indexname, indexdef FROM pg_indexes
            WHERE schemaname = 'public' AND tablename <> 'alembic_version'
            ORDER BY tablename, indexname
        """,
        ),
    }


def apply_snapshot(dsn, *, previous=False):
    with psycopg2.connect(dsn) as conn, conn.cursor() as cur:
        cur.execute((ROOT / "schema.sql").read_text(encoding="utf-8"))
        if previous:
            cur.execute("ALTER TABLE trips DROP COLUMN status")


def assert_current_revision(dsn):
    assert rows(dsn, "SELECT version_num FROM alembic_version") == [("20261208_0013",)]


def test_empty_database_initializes_through_application_and_restarts(isolated_database, pg_dsn):
    dsn = isolated_database
    assert rows(dsn, "SELECT tablename FROM pg_tables WHERE schemaname = 'public'") == []
    start_application(dsn)
    assert_current_revision(dsn)
    contract = schema_contract(dsn)
    assert contract == schema_contract(pg_dsn)
    users = rows(dsn, "SELECT username, password, is_admin FROM users ORDER BY id")
    assert len(users) == 1
    assert users[0][0] == "admin" and users[0][2] is True
    assert check_password_hash(users[0][1], "test-startup-password")

    start_application(dsn)
    db.apply_pending_migrations()
    assert_current_revision(dsn)
    assert schema_contract(dsn) == contract
    assert rows(dsn, "SELECT username, password, is_admin FROM users ORDER BY id") == users


def test_schema_snapshot_and_alembic_do_not_conflict_on_startup(isolated_database):
    dsn = isolated_database
    apply_snapshot(dsn)
    before = schema_contract(dsn)
    start_application(dsn)
    assert_current_revision(dsn)
    assert schema_contract(dsn) == before
    start_application(dsn)
    db.apply_pending_migrations()
    assert schema_contract(dsn) == before


@pytest.mark.parametrize("versioned", [False, True])
def test_previous_schema_upgrade_preserves_history_and_matches_fresh_schema(
    isolated_database,
    pg_dsn,
    versioned,
):
    dsn = isolated_database
    if versioned:
        config = Config()
        config.set_main_option("script_location", str(ROOT / "backend" / "alembic"))
        config.set_main_option("sqlalchemy.url", dsn)
        command.upgrade(config, "20260521_0005")
    else:
        apply_snapshot(dsn, previous=True)
    with psycopg2.connect(dsn) as conn, conn.cursor() as cur:
        cur.execute("INSERT INTO vehicles (name) VALUES ('History vehicle') RETURNING id")
        vehicle = cur.fetchone()[0]
        for start, end, deleted in [(100, 120, None), (None, None, None), (90, None, "2026-05-02")]:
            cur.execute(
                """
                INSERT INTO trips
                    (vehicle_id, date, driver, purpose, odo_start, odo_end, deleted_at)
                VALUES (%s, '2026-05-01', 'Jan', 'History', %s, %s, %s)
            """,
                (vehicle, start, end, deleted),
            )
        cur.execute("INSERT INTO equipment (vehicle_id, name) VALUES (%s, 'Pompa')", (vehicle,))
        cur.execute("""
            INSERT INTO trip_equipment (trip_id, equipment_id, quantity_used, minutes_used)
            SELECT t.id, e.id, 1, 20 FROM trips t JOIN equipment e ON e.vehicle_id = t.vehicle_id
        """)
    with psycopg2.connect(dsn) as conn, conn.cursor() as cur:
        cur.execute("SELECT * FROM trips ORDER BY id")
        old_trip_columns = [desc.name for desc in cur.description]
        trips = cur.fetchall()
    with psycopg2.connect(dsn) as conn, conn.cursor() as cur:
        cur.execute("SELECT * FROM trip_equipment ORDER BY id")
        old_equipment_columns = [desc.name for desc in cur.description]
        equipment = cur.fetchall()

    start_application(dsn)
    assert_current_revision(dsn)
    assert rows(dsn, "SELECT status FROM trips ORDER BY id") == [("COMPLETED",)] * 3
    with psycopg2.connect(dsn) as conn, conn.cursor() as cur:
        cur.execute("SELECT * FROM trips ORDER BY id")
        new_columns = [desc.name for desc in cur.description]
        new_rows = cur.fetchall()
    assert "status" in new_columns
    assert "client_mutation_id" in new_columns
    old_indexes = [new_columns.index(name) for name in old_trip_columns]
    assert [[row[i] for i in old_indexes] for row in new_rows] == [list(row) for row in trips]
    with psycopg2.connect(dsn) as conn, conn.cursor() as cur:
        cur.execute("SELECT * FROM trip_equipment ORDER BY id")
        new_eq_columns = [desc.name for desc in cur.description]
        new_equipment = cur.fetchall()
    old_eq_indexes = [new_eq_columns.index(name) for name in old_equipment_columns]
    assert [[row[i] for i in old_eq_indexes] for row in new_equipment] == [
        list(row) for row in equipment
    ]
    contract = schema_contract(dsn)
    assert contract == schema_contract(pg_dsn)
    start_application(dsn)
    db.apply_pending_migrations()
    assert_current_revision(dsn)
    assert schema_contract(dsn) == contract
    with psycopg2.connect(dsn) as conn, conn.cursor() as cur:
        cur.execute("SELECT * FROM trip_equipment ORDER BY id")
        final_eq_columns = [desc.name for desc in cur.description]
        final_equipment = cur.fetchall()
    final_eq_indexes = [final_eq_columns.index(name) for name in old_equipment_columns]
    assert [[row[i] for i in final_eq_indexes] for row in final_equipment] == [
        list(row) for row in equipment
    ]


def test_startup_rejects_invalid_legacy_data_without_stamping_head(isolated_database):
    dsn = isolated_database
    with psycopg2.connect(dsn) as conn, conn.cursor() as cur:
        cur.execute((ROOT / "backend" / "alembic" / "baseline.sql").read_text(encoding="utf-8"))
        cur.execute("INSERT INTO vehicles (name) VALUES ('Legacy') RETURNING id")
        vehicle = cur.fetchone()[0]
        cur.execute(
            """
            INSERT INTO trips (vehicle_id, date, driver, purpose, odo_start)
            VALUES (%s, '2026-05-01', 'Jan', 'Legacy', -10)
        """,
            (vehicle,),
        )
    before = rows(dsn, "SELECT * FROM trips")
    with pytest.raises(RuntimeError, match="Failed to apply pending Alembic migrations") as error:
        start_application(dsn)
    cause = error.value.__cause__
    assert isinstance(cause, IntegrityError)
    assert "check constraint" in str(cause.orig).lower() or "check constraint" in str(cause).lower()
    assert rows(dsn, "SELECT * FROM trips") == before
    assert rows(dsn, "SELECT to_regclass('public.alembic_version')") == [(None,)]


def test_missing_bootstrap_password_aborts_startup(isolated_database, monkeypatch):
    monkeypatch.delenv("BOOTSTRAP_ADMIN_PASSWORD")
    with pytest.raises(RuntimeError, match="initialize database"):
        start_application(isolated_database)


def test_http_trip_replays_are_bound_to_actor_and_preserve_equipment(isolated_database):
    dsn = isolated_database
    app = start_application(dsn)
    with psycopg2.connect(dsn) as conn, conn.cursor() as cur:
        cur.execute("INSERT INTO vehicles (name) VALUES ('Pilot vehicle') RETURNING id")
        vehicle_id = cur.fetchone()[0]
        cur.execute(
            "INSERT INTO equipment (vehicle_id, name, track_runtime) "
            "VALUES (%s, 'Pump', TRUE) RETURNING id",
            (vehicle_id,),
        )
        equipment_id = cur.fetchone()[0]

    client = app.test_client()
    with client.session_transaction() as session:
        session.update(user_id=1, username="admin", _csrf_token="test-token")
    auth = client.get("/api/session").get_json()
    headers = {"X-OSP-Actor": auth["user_id"], "X-CSRFToken": auth["csrf_token"]}
    start = {
        "vehicle_id": str(vehicle_id),
        "date": "2026-05-01",
        "driver": "Test",
        "purpose": "Training",
        "odo_start": "100",
        "time_start": "10:00",
        "client_mutation_id": str(uuid4()),
    }
    incomplete = {**start, "trip_mode": "completed"}
    assert client.post("/api/trips", data=incomplete, headers=headers).status_code == 400
    saved = client.post("/api/trips", data=start, headers=headers)
    assert saved.status_code == 200, saved.get_json()
    trip_id = saved.get_json()["trip_id"]
    report = ReportRepository()
    report_range = ("2026-05-01", "2026-05-31", vehicle_id)
    with closing(psycopg2.connect(dsn)) as conn, conn.cursor(cursor_factory=RealDictCursor) as cur:
        assert report.get_trip_entries(*report_range, cur=cur) == []
    assert client.post("/api/trips", data=start, headers=headers).get_json()["trip_id"] == trip_id
    assert (
        client.post(
            "/api/trips",
            data=start,
            headers={**headers, "X-OSP-Actor": "2"},
        ).status_code
        == 403
    )

    finish_path = f"/api/trips/{trip_id}/finish"
    finish = MultiDict(
        {
            "odo_end": "110",
            "time_end": "10:30",
            "client_mutation_id": str(uuid4()),
            "eq_id[]": str(equipment_id),
            "eq_qty[]": "1",
            "eq_min[]": "15",
            "notes": "After training",
        }
    )
    invalid = finish.copy()
    invalid["eq_id[]"] = "99999"
    assert client.post(finish_path, data=invalid, headers=headers).status_code == 400
    assert rows(dsn, "SELECT status FROM trips") == [("ACTIVE",)]
    completed = client.post(finish_path, data=finish, headers=headers)
    assert completed.status_code == 200, completed.get_json()
    assert client.post(finish_path, data=finish, headers=headers).get_json()["trip_id"] == trip_id
    finish["eq_min[]"] = "20"
    assert client.post(finish_path, data=finish, headers=headers).status_code == 400
    assert rows(dsn, "SELECT id, status, odo_end, notes FROM trips") == [
        (trip_id, "COMPLETED", 110, "After training"),
    ]
    assert rows(dsn, "SELECT trip_id, equipment_id, minutes_used FROM trip_equipment") == [
        (trip_id, equipment_id, 15),
    ]
    with closing(psycopg2.connect(dsn)) as conn, conn.cursor(cursor_factory=RealDictCursor) as cur:
        assert report.get_trip_entries(*report_range, cur=cur)[0]["id"] == trip_id
        assert report.get_total_km(*report_range, cur=cur) == 10
        assert report.get_equipment_usage(*report_range, cur=cur)[0]["minutes_used"] == 15
