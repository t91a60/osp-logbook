import gzip
import os
import shutil
import subprocess
import uuid

import psycopg2
import pytest

pytestmark = pytest.mark.integration

ROOT = __import__("pathlib").Path(__file__).resolve().parents[2]


@pytest.mark.skipif(
    shutil.which("pg_dump") is None
    or shutil.which("psql") is None
    or os.environ.get("CI") == "true",
    reason="pg_dump/psql not available or CI environment (version mismatch)",
)
def test_backup_restore_roundtrip(pg_dsn):
    """Real restore test: dump a populated DB and restore into a fresh one."""
    admin_dsn = pg_dsn
    src_name = "restore_src_" + uuid.uuid4().hex
    dst_name = "restore_dst_" + uuid.uuid4().hex

    admin = psycopg2.connect(admin_dsn)
    admin.autocommit = True
    with admin.cursor() as cur:
        cur.execute(f'CREATE DATABASE "{src_name}"')
        cur.execute(f'CREATE DATABASE "{dst_name}"')
    admin.close()

    src_dsn = admin_dsn.rsplit("/", 1)[0] + "/" + src_name + "?sslmode=disable"
    dst_dsn = admin_dsn.rsplit("/", 1)[0] + "/" + dst_name + "?sslmode=disable"
    dump_path = os.path.join(str(ROOT), "tmp_restore_test.sql.gz")

    try:
        # Populate source
        with psycopg2.connect(src_dsn) as conn:
            conn.autocommit = True
            with conn.cursor() as cur:
                cur.execute((ROOT / "schema.sql").read_text(encoding="utf-8"))
                cur.execute("INSERT INTO vehicles (name) VALUES ('Test vehicle')")
                cur.execute(
                    "INSERT INTO trips (vehicle_id, date, driver, purpose, status) "
                    "VALUES (1, '2026-05-01', 'Jan', 'Akcja', 'COMPLETED')"
                )

        # Dump (gzipped)
        with open(dump_path, "wb") as f:
            p = subprocess.run(
                ["pg_dump", src_dsn, "--no-owner", "--no-acl"],
                stdout=subprocess.PIPE,
                check=True,
            )
            f.write(gzip.compress(p.stdout))

        # Restore
        with open(dump_path, "rb") as f:
            sql = gzip.decompress(f.read()).decode("utf-8")
        subprocess.run(
            ["psql", dst_dsn, "-v", "ON_ERROR_STOP=1"],
            input=sql,
            text=True,
            check=True,
            capture_output=True,
        )

        # Verify data survived
        with psycopg2.connect(dst_dsn) as conn, conn.cursor() as cur:
            cur.execute("SELECT COUNT(*) FROM trips")
            assert cur.fetchone()[0] == 1
            cur.execute("SELECT COUNT(*) FROM vehicles")
            assert cur.fetchone()[0] == 1
    finally:
        admin = psycopg2.connect(admin_dsn)
        admin.autocommit = True
        with admin.cursor() as cur:
            cur.execute(f'DROP DATABASE IF EXISTS "{src_name}"')
            cur.execute(f'DROP DATABASE IF EXISTS "{dst_name}"')
        admin.close()
        if os.path.exists(dump_path):
            os.remove(dump_path)
