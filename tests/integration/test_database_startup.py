from contextlib import closing
from pathlib import Path
from uuid import uuid4

import psycopg2
import pytest
from alembic.config import Config
from sqlalchemy.exc import IntegrityError
from werkzeug.security import check_password_hash

from alembic import command
from app import create_app
from backend import db
from backend.config import DevelopmentConfig

pytestmark = pytest.mark.integration
ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture
def isolated_database(pg_dsn, monkeypatch):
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
    monkeypatch.delenv("RATELIMIT_STORAGE_URI", raising=False)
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
        SECRET_KEY = "test-database-startup"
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
    assert rows(dsn, "SELECT version_num FROM alembic_version") == [("20261010_0010",)]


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
        config.set_main_option("script_location", str(ROOT / "alembic"))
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
        cur.execute((ROOT / "alembic" / "baseline.sql").read_text(encoding="utf-8"))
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
