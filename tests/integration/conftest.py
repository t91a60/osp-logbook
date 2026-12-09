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


@pytest.fixture(scope="session", autouse=True)
def require_integration_backends():
    """Skip the whole integration suite when no database/cache can be reached.

    Without this, unavailable Docker turns every integration test into a
    fixture ERROR. An explicit pair of DSNs is enough to run against
    externally managed services.
    """
    if os.environ.get("OSP_TEST_POSTGRES_DSN") and os.environ.get("OSP_TEST_REDIS_URL"):
        return
    if _docker_is_reachable():
        return
    pytest.skip(
        "integration tests require Docker, or both OSP_TEST_POSTGRES_DSN and "
        "OSP_TEST_REDIS_URL pointing at reachable PostgreSQL and Redis instances"
    )


@pytest.fixture(scope="session")
def redis_container():
    with RedisContainer("redis:7-alpine") as container:
        yield container


@pytest.fixture(scope="session")
def redis_url(request):
    # Resolve the gate first: explicit fixture requests can be set up before
    # autouse session fixtures, which would otherwise let containers start.
    request.getfixturevalue("require_integration_backends")
    if dsn := os.environ.get("OSP_TEST_REDIS_URL"):
        return dsn
    redis_container = request.getfixturevalue("redis_container")
    host = redis_container.get_container_host_ip()
    port = redis_container.get_exposed_port(6379)
    return f"redis://{host}:{port}/0"


@pytest.fixture(scope="session")
def pg_container():
    with PostgresContainer(
        "postgres:17-alpine",
        dbname="test_osp",
        username="test",
        password="test",
    ) as container:
        yield container


@pytest.fixture(scope="session")
def pg_dsn(request):
    # Resolve the gate first: explicit fixture requests can be set up before
    # autouse session fixtures, which would otherwise let containers start.
    request.getfixturevalue("require_integration_backends")
    if dsn := os.environ.get("OSP_TEST_POSTGRES_DSN"):
        return dsn
    pg_container = request.getfixturevalue("pg_container")
    return pg_container.get_connection_url().replace("postgresql+psycopg2://", "postgresql://")


@pytest.fixture(scope="session", autouse=True)
def apply_schema(pg_dsn):
    schema_path = pathlib.Path(__file__).resolve().parents[2] / "schema.sql"
    schema_sql = schema_path.read_text(encoding="utf-8")
    conn = psycopg2.connect(pg_dsn)
    conn.autocommit = True
    try:
        with conn.cursor() as cur:
            cur.execute(schema_sql)
    finally:
        conn.close()
