import os
import pathlib

import psycopg2
import pytest
from testcontainers.postgres import PostgresContainer
from testcontainers.redis import RedisContainer


def _docker_is_reachable():
    """Return True when a Docker daemon answers, so testcontainers can start."""
    try:
        import docker
    except ImportError:
        return False
    try:
        client = docker.from_env()
        client.ping()
    except Exception:  # Docker errors are diverse: missing socket, permission, down.
        return False
    return True


def _postgres_available():
    """PostgreSQL is runnable with an explicit DSN or a reachable Docker daemon."""
    return bool(os.environ.get("OSP_TEST_POSTGRES_DSN")) or _docker_is_reachable()


@pytest.fixture(scope="session")
def redis_container():
    # Gate Redis on its own prerequisites: postgres-only runs must not need it.
    if not _docker_is_reachable():
        pytest.skip("Redis integration tests require Docker or OSP_TEST_REDIS_URL")
    with RedisContainer("redis:7-alpine") as container:
        yield container


@pytest.fixture(scope="session")
def redis_url(request):
    if dsn := os.environ.get("OSP_TEST_REDIS_URL"):
        return dsn
    redis_container = request.getfixturevalue("redis_container")
    host = redis_container.get_container_host_ip()
    port = redis_container.get_exposed_port(6379)
    return f"redis://{host}:{port}/0"


@pytest.fixture(scope="session")
def pg_container():
    # Gate PostgreSQL on its own prerequisites, independent of Redis.
    if not _docker_is_reachable():
        pytest.skip("PostgreSQL integration tests require Docker or OSP_TEST_POSTGRES_DSN")
    with PostgresContainer(
        "postgres:17-alpine",
        dbname="test_osp",
        username="test",
        password="test",
    ) as container:
        yield container


@pytest.fixture(scope="session")
def pg_dsn(request):
    if dsn := os.environ.get("OSP_TEST_POSTGRES_DSN"):
        return dsn
    pg_container = request.getfixturevalue("pg_container")
    return pg_container.get_connection_url().replace("postgresql+psycopg2://", "postgresql://")


@pytest.fixture(scope="session", autouse=True)
def apply_schema(request):
    # Only prepare the schema when PostgreSQL itself is available; tests that
    # need it request pg_dsn and skip there. Redis-only tests still run.
    if not _postgres_available():
        return
    pg_dsn = request.getfixturevalue("pg_dsn")
    schema_path = pathlib.Path(__file__).resolve().parents[2] / "schema.sql"
    schema_sql = schema_path.read_text(encoding="utf-8")
    conn = psycopg2.connect(pg_dsn)
    conn.autocommit = True
    try:
        with conn.cursor() as cur:
            cur.execute(schema_sql)
    finally:
        conn.close()
