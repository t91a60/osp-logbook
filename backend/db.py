import logging
import os
import threading
import time
from contextlib import suppress
from pathlib import Path

import psycopg2
import psycopg2.extensions
from alembic import command
from alembic.config import Config as AlembicConfig
from flask import Flask, g
from psycopg2.extras import RealDictCursor
from psycopg2.pool import ThreadedConnectionPool
from sqlalchemy.exc import SQLAlchemyError
from werkzeug.security import generate_password_hash

from backend.config import production_mode

logger = logging.getLogger(__name__)

_db_pool: ThreadedConnectionPool | None = None
_db_pool_lock: threading.Lock = threading.Lock()
ADMIN_PLACEHOLDER_PASSWORD = "CHANGE_ME_RUN_FLASK_INIT"
# Bundled inside the package, so a pip-installed wheel resolves them too.
ALEMBIC_INI_PATH = Path(__file__).resolve().parent / "alembic.ini"
ALEMBIC_SCRIPT_PATH = Path(__file__).resolve().parent / "alembic"


def _pool_size(name: str, default: int) -> int:
    raw = os.environ.get(name)
    if raw is None or raw == "":
        return default
    try:
        value = int(raw)
    except (TypeError, ValueError):
        logger.warning("Invalid %s=%r; using %d", name, raw, default)
        return default
    return value if value > 0 else default


def _create_pool() -> ThreadedConnectionPool:
    """Create a new connection pool."""
    database_url = os.environ.get("DATABASE_URL")
    options = psycopg2.extensions.parse_dsn(database_url) if database_url else {}
    minconn = _pool_size("DB_POOL_MIN", 1)
    maxconn = _pool_size("DB_POOL_MAX", 5)
    if maxconn < minconn:
        maxconn = minconn
    return ThreadedConnectionPool(
        minconn=minconn,
        maxconn=maxconn,
        dsn=database_url,
        sslmode=options.get("sslmode", "require"),
        connect_timeout=10,
        application_name="osp-logbook",
        keepalives_idle=60,
        keepalives_interval=10,
    )


def get_pool() -> ThreadedConnectionPool:
    global _db_pool
    if _db_pool is None:
        with _db_pool_lock:
            if _db_pool is None:
                _db_pool = _create_pool()
    return _db_pool


def reset_pool() -> ThreadedConnectionPool:
    """Close idle connections and create a fresh pool.

    D.7 decision note:
    ``ThreadedConnectionPool.closeall()`` also closes connections that are
    currently checked out by other request threads.  This is acceptable here
    because ``reset_pool()`` is only invoked from ``get_db()`` after a
    connection attempt has already failed (OperationalError/InterfaceError):
    with the DB unreachable, every in-flight request using this pool is failing
    anyway, so tearing the pool down cannot make a healthy request worse.
    ``reset_pool()`` holds ``_db_pool_lock`` while closing only the *old* pool
    object; ``close_db()`` never waits on that lock (it reads a plain reference),
    so no deadlock is possible between the two.
    """
    global _db_pool
    with _db_pool_lock:
        if _db_pool is not None:
            with suppress(Exception):
                _db_pool.closeall()
        _db_pool = _create_pool()
    return _db_pool


def get_db() -> psycopg2.extensions.connection:
    if "db" not in g:
        last_error = None
        for attempt in range(1, 4):
            try:
                conn = get_pool().getconn()
                conn.autocommit = False
                g.db = conn
                break
            except (psycopg2.OperationalError, psycopg2.InterfaceError) as exc:
                last_error = exc
                logger.warning("DB connection failed (attempt %d/3): %s", attempt, exc)
                reset_pool()
                if attempt < 3:
                    time.sleep(1)
        else:
            if last_error is None:
                last_error = RuntimeError("DB connection failed after 3 attempts")
            logger.error("DB connection failed after 3 attempts: %s", last_error)
            raise last_error
    return g.db


def get_cursor(conn: psycopg2.extensions.connection) -> RealDictCursor:
    """Returns a cursor with RealDictCursor for dict-like row access."""
    return conn.cursor(cursor_factory=RealDictCursor)


def close_db(e: BaseException | None = None) -> None:
    db = g.pop("db", None)
    if db is not None:
        try:
            if not db.closed:
                with suppress(Exception):
                    db.rollback()
            # D.7: reading the module-global reference without _db_pool_lock is
            # an atomic reference read in CPython.  If the pool was replaced /
            # reset meanwhile, putconn() below raises and we fall back to a
            # direct db.close() — the request still releases its connection.
            pool = _db_pool
            if pool is not None:
                try:
                    pool.putconn(db, close=bool(db.closed))
                except Exception:
                    # Pool may have been reset — close connection directly
                    with suppress(Exception):
                        db.close()
            else:
                with suppress(Exception):
                    db.close()
        except Exception:
            with suppress(Exception):
                db.close()


def check_db_health() -> bool:
    """Check if the database connection is healthy."""
    try:
        conn = get_db()
        cur = get_cursor(conn)
        try:
            cur.execute("SELECT 1")
            return True
        finally:
            cur.close()
    except Exception:
        logger.exception("DB health check failed")
        return False


def _fetch_schema_version(conn: psycopg2.extensions.connection) -> int | None:
    with get_cursor(conn) as cur:
        cur.execute(
            """
            SELECT EXISTS (
                SELECT 1
                FROM information_schema.tables
                WHERE table_schema = 'public' AND table_name = 'schema_version'
            ) AS exists;
            """
        )
        row = cur.fetchone()
        exists = bool(row["exists"]) if row else False
        if not exists:
            return None

        cur.execute("SELECT version FROM schema_version ORDER BY version DESC LIMIT 1;")
        row = cur.fetchone()
        return int(row["version"]) if row else None


def apply_pending_migrations() -> None:
    database_url = (os.environ.get("DATABASE_URL") or "").strip()
    if not database_url:
        raise RuntimeError("DATABASE_URL environment variable is required for Alembic migrations.")
    if not ALEMBIC_INI_PATH.exists():
        raise RuntimeError(f"Alembic config file missing: {ALEMBIC_INI_PATH}")
    if not ALEMBIC_SCRIPT_PATH.exists():
        raise RuntimeError(f"Alembic script directory missing: {ALEMBIC_SCRIPT_PATH}")

    alembic_cfg = AlembicConfig(str(ALEMBIC_INI_PATH))
    alembic_cfg.set_main_option("script_location", str(ALEMBIC_SCRIPT_PATH))
    alembic_cfg.set_main_option("sqlalchemy.url", database_url.replace("%", "%%"))
    command.upgrade(alembic_cfg, "head")


def log_schema_version() -> None:
    pool = get_pool()
    conn = None
    try:
        conn = pool.getconn()
        conn.autocommit = True
        version = _fetch_schema_version(conn)
        if version is None:
            logger.warning("schema_version table missing or empty")
        else:
            logger.info("Schema version at startup: %s", version)
    except Exception:
        logger.exception("Failed to log schema_version at startup")
    finally:
        if conn is not None:
            pool.putconn(conn, close=bool(conn.closed))


def init_db() -> None:
    """Validate baseline schema and ensure admin account is initialized."""
    conn = None
    pool = get_pool()
    try:
        conn = pool.getconn()
        conn.autocommit = False

        with get_cursor(conn) as cur:
            cur.execute(
                """
                SELECT EXISTS (
                    SELECT 1
                    FROM information_schema.tables
                    WHERE table_schema = 'public' AND table_name = 'users'
                ) AS exists;
                """
            )
            row = cur.fetchone()
            if not (row and row["exists"]):
                conn.rollback()
                raise RuntimeError("Run: psql $DATABASE_URL -f schema.sql first")

            cur.execute("SELECT id, password FROM users WHERE username = %s;", ("admin",))
            admin_row = cur.fetchone()
            admin_password = os.environ.get("BOOTSTRAP_ADMIN_PASSWORD")

            admin_missing = admin_row is None
            needs_password_update = (
                admin_missing or admin_row["password"] == ADMIN_PLACEHOLDER_PASSWORD
            )
            generated_password = None

            if needs_password_update:
                if not admin_password:
                    conn.rollback()
                    logger.error(
                        "Konto admin ma hasło-placeholder z schema.sql — logowanie "
                        "nie zadziała. Ustaw BOOTSTRAP_ADMIN_PASSWORD i uruchom init_db()."
                    )
                    raise RuntimeError("Set BOOTSTRAP_ADMIN_PASSWORD before running init_db()")
                generated_password = generate_password_hash(admin_password)

            if admin_missing:
                cur.execute(
                    """
                    INSERT INTO users (username, password, display_name, is_admin)
                    VALUES (%s, %s, %s, %s)
                    ON CONFLICT (username) DO NOTHING
                    RETURNING id;
                    """,
                    ("admin", generated_password, "Administrator", True),
                )
                cur.fetchone()
            elif admin_row["password"] == ADMIN_PLACEHOLDER_PASSWORD:
                cur.execute(
                    """
                    UPDATE users
                    SET password = %s,
                        display_name = %s,
                        is_admin = %s
                    WHERE id = %s;
                    """,
                    (generated_password, "Administrator", True, admin_row["id"]),
                )

        conn.commit()
        version = _fetch_schema_version(conn)
        if version is None:
            logger.warning("schema_version table missing or empty")
        else:
            logger.info("Schema version at startup: %s", version)
    except Exception:
        if conn is not None and not conn.closed:
            conn.rollback()
        raise
    finally:
        if conn is not None:
            pool.putconn(conn, close=bool(conn.closed))


def register_db(app: Flask) -> None:
    """Registers DB teardown cleanup with the app context."""
    app.teardown_appcontext(close_db)
    is_production = production_mode()
    try:
        apply_pending_migrations()
        logger.info("Database migrations checked at startup")
    except (psycopg2.Error, RuntimeError, SQLAlchemyError) as exc:
        if app.testing or not is_production:
            logger.warning(
                "apply_pending_migrations() failed in non-production mode; continuing startup: %s",
                exc,
            )
            return
        logger.exception("apply_pending_migrations() failed during register_db()")
        raise RuntimeError("Failed to apply pending Alembic migrations during startup.") from exc
    try:
        init_db()
    except (psycopg2.Error, RuntimeError) as exc:
        if is_production and not app.testing:
            raise RuntimeError("Failed to initialize database during startup.") from exc
        logger.warning(
            "init_db() failed during register_db(); app will continue without startup DB init: %s",
            exc,
        )
        return
    try:
        log_schema_version()
    except (psycopg2.Error, RuntimeError) as exc:
        logger.warning(
            "Failed to log schema_version after init_db(); continuing startup: %s",
            exc,
        )
