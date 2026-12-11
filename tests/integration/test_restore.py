import gzip
import hashlib
import os
import shutil
import subprocess
from contextlib import closing
from pathlib import Path
from uuid import uuid4

import psycopg2
import pytest
from psycopg2.extensions import make_dsn

from backend.db import apply_pending_migrations

pytestmark = pytest.mark.integration
ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture
def restore_databases(pg_dsn):
    names = [f"osp_restore_{uuid4().hex}" for _ in range(3)]
    with closing(psycopg2.connect(pg_dsn)) as admin:
        admin.autocommit = True
        with admin.cursor() as cur:
            # Identifiers contain only our static prefix and UUID hex.
            for name in names:
                cur.execute(f'CREATE DATABASE "{name}"')
            try:
                yield [make_dsn(pg_dsn, dbname=name) for name in names]
            finally:
                for name in names:
                    cur.execute(f'DROP DATABASE "{name}"')


def script(name, *args, env):
    return subprocess.run(
        ["bash", str(ROOT / "scripts" / name), *map(str, args)],
        env=env,
        text=True,
        capture_output=True,
        check=False,
    )


@pytest.mark.skipif(
    shutil.which("pg_dump") is None or shutil.which("psql") is None,
    reason="PostgreSQL client tools are required",
)
def test_backup_restore_scripts(restore_databases, pg_dsn, tmp_path, monkeypatch):
    src_dsn, dst_dsn, broken_dsn = restore_databases
    with closing(psycopg2.connect(pg_dsn)) as conn, conn.cursor() as cur:
        cur.execute("SHOW server_version_num")
        server_major = int(cur.fetchone()[0]) // 10000
    version = subprocess.check_output(["pg_dump", "--version"], text=True)
    if int(version.split()[2].split(".")[0]) < server_major:
        pytest.skip("pg_dump must be at least as recent as PostgreSQL server")

    # Create current schema and version metadata through real migrations.
    from sqlalchemy.engine import URL

    settings = psycopg2.extensions.parse_dsn(src_dsn)
    uri = URL.create(
        "postgresql",
        username=settings.get("user"),
        password=settings.get("password"),
        host=settings.get("host"),
        port=int(settings.get("port", "5432")),
        database=settings["dbname"],
        query={"sslmode": settings.get("sslmode", "disable")},
    ).render_as_string(hide_password=False)
    monkeypatch.setenv("DATABASE_URL", uri)
    apply_pending_migrations()
    with closing(psycopg2.connect(src_dsn)) as conn, conn, conn.cursor() as cur:
        cur.execute("INSERT INTO vehicles (name) VALUES ('Test vehicle') RETURNING id")
        vehicle = cur.fetchone()[0]
        cur.execute(
            "INSERT INTO trips (vehicle_id, date, driver, purpose, status) "
            "VALUES (%s, '2026-05-01', 'Synthetic driver', 'Training', 'COMPLETED')",
            (vehicle,),
        )

    env = {
        **os.environ,
        "DATABASE_URL": src_dsn,
        "OSP_BACKUP_DIR": str(tmp_path),
        "OSP_RESTORE_DATABASE_URL": "",
    }
    result = script("osp-backup.sh", env=env)
    assert result.returncode == 0, result.stderr
    (archive,) = tmp_path.glob("*.sql.gz")
    assert archive.stat().st_mode & 0o777 == 0o600
    restore = script("osp-restore.sh", archive, dst_dsn, env=env)
    assert restore.returncode == 0, restore.stderr
    assert "20261208_0013" in restore.stdout
    assert dst_dsn not in restore.stdout
    assert script("osp-restore.sh", archive, env=env).returncode != 0
    assert script("osp-restore.sh", archive, src_dsn, env=env).returncode != 0
    assert script("osp-restore.sh", archive, dst_dsn, env=env).returncode != 0
    with closing(psycopg2.connect(dst_dsn)) as conn, conn.cursor() as cur:
        cur.execute("SELECT driver FROM trips")
        assert cur.fetchall() == [("Synthetic driver",)]

    broken = tmp_path / "broken.sql.gz"
    broken.write_bytes(gzip.compress(b"CREATE TABLE must_roll_back (id INT);\nSELECT 1/0;\n"))
    checksum = broken.with_suffix(".gz.sha256")
    checksum.write_text("0" * 64 + "  broken.sql.gz\n")
    assert "SHA-256" in script("osp-restore.sh", broken, broken_dsn, env=env).stderr
    checksum.write_text(hashlib.sha256(broken.read_bytes()).hexdigest() + "  broken.sql.gz\n")
    assert script("osp-restore.sh", broken, broken_dsn, env=env).returncode != 0
    with closing(psycopg2.connect(broken_dsn)) as conn, conn.cursor() as cur:
        cur.execute("SELECT to_regclass('public.must_roll_back')")
        assert cur.fetchone()[0] is None
