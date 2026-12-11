from io import StringIO
from pathlib import Path

from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory


def test_lifecycle_migration_generates_postgresql_ddl():
    config = Config()
    config.set_main_option(
        "script_location", str(Path(__file__).resolve().parents[1] / "backend" / "alembic")
    )
    config.set_main_option("sqlalchemy.url", "postgresql://localhost/unused_offline")
    scripts = ScriptDirectory.from_config(config)
    assert scripts.get_current_head() == "20261208_0013"

    output = StringIO()
    config.output_buffer = output
    command.upgrade(config, "20260521_0005:head", sql=True)
    ddl = output.getvalue()
    assert (
        "ALTER TABLE trips ADD COLUMN IF NOT EXISTS status TEXT NOT NULL DEFAULT 'COMPLETED'" in ddl
    )
    assert "CHECK (status IN ('ACTIVE', 'COMPLETED'))" in ddl
    assert "CREATE UNIQUE INDEX IF NOT EXISTS uq_trips_active_vehicle" in ddl
    assert "ON trips (vehicle_id)" in ddl
    assert "WHERE status = 'ACTIVE' AND deleted_at IS NULL" in ddl
    assert "DROP TABLE" not in ddl
    assert "DELETE FROM" not in ddl
    assert "UPDATE trips" not in ddl
