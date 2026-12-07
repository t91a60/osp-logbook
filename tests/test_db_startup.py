"""Startup contract tests for backend/db.py without a live PostgreSQL server."""

import logging
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
from alembic import command
from alembic.config import Config
from flask import Flask

from backend import db as db_module


def _connection_with_cursor(fetchone_side_effect):
    pool = MagicMock()
    conn = MagicMock()
    conn.closed = False
    pool.getconn.return_value = conn

    cur = MagicMock()
    cur.__enter__ = lambda self: self
    cur.__exit__ = MagicMock(return_value=False)
    cur.fetchone.side_effect = fetchone_side_effect
    conn.cursor.return_value = cur
    return pool, conn, cur


class TestFetchSchemaVersion:
    def test_returns_none_when_schema_version_table_is_missing(self):
        pool, _conn, _cur = _connection_with_cursor([{"exists": False}])
        conn = pool.getconn.return_value

        assert db_module._fetch_schema_version(conn) is None

    def test_returns_none_when_schema_version_table_is_empty(self):
        pool, _conn, _cur = _connection_with_cursor([{"exists": True}, None])
        conn = pool.getconn.return_value

        assert db_module._fetch_schema_version(conn) is None

    def test_returns_latest_version_as_int(self):
        pool, _conn, _cur = _connection_with_cursor([{"exists": True}, {"version": 13}])
        conn = pool.getconn.return_value

        assert db_module._fetch_schema_version(conn) == 13


class TestLogSchemaVersion:
    @patch("backend.db.get_pool")
    @patch("backend.db._fetch_schema_version", return_value=None)
    def test_warns_when_version_is_missing(self, _mock_version, mock_get_pool, caplog):
        caplog.set_level(logging.DEBUG, logger="backend.db")
        pool, conn, _cur = _connection_with_cursor([])
        mock_get_pool.return_value = pool

        db_module.log_schema_version()

        assert "schema_version table missing or empty" in caplog.text
        pool.putconn.assert_called_once_with(conn, close=False)

    @patch("backend.db.get_pool")
    @patch("backend.db._fetch_schema_version", return_value=13)
    def test_logs_current_version(self, _mock_version, mock_get_pool, caplog):
        caplog.set_level(logging.DEBUG, logger="backend.db")
        pool, _conn, _cur = _connection_with_cursor([])
        mock_get_pool.return_value = pool

        db_module.log_schema_version()

        assert "Schema version at startup: 13" in caplog.text

    @patch("backend.db.get_pool")
    def test_connection_error_is_logged_without_escaping(self, mock_get_pool, caplog):
        caplog.set_level(logging.DEBUG, logger="backend.db")
        pool = MagicMock()
        pool.getconn.side_effect = RuntimeError("pool unavailable")
        mock_get_pool.return_value = pool

        db_module.log_schema_version()

        assert "Failed to log schema_version at startup" in caplog.text


class TestInitDbBootstrap:
    @patch("backend.db._fetch_schema_version", return_value=13)
    @patch("backend.db.get_pool")
    def test_inserts_bootstrap_admin_when_missing(self, mock_get_pool, _mock_version, monkeypatch):
        monkeypatch.setenv("BOOTSTRAP_ADMIN_PASSWORD", "StrongBootstrapPassword123")
        pool, conn, cur = _connection_with_cursor([{"exists": True}, None, {"id": 1}])
        mock_get_pool.return_value = pool

        db_module.init_db()

        insert_calls = [
            call for call in cur.execute.call_args_list if "INSERT INTO users" in call.args[0]
        ]
        assert len(insert_calls) == 1
        assert insert_calls[0].args[1][0] == "admin"
        assert insert_calls[0].args[1][1] != "StrongBootstrapPassword123"
        assert insert_calls[0].args[1][3] is True
        conn.commit.assert_called_once()


class TestRegisterDb:
    def _app(self, *, testing=False):
        app = Flask(__name__)
        app.testing = testing
        return app

    @patch("backend.db.log_schema_version")
    @patch("backend.db.init_db")
    @patch("backend.db.apply_pending_migrations")
    def test_production_raises_when_migrations_fail(
        self, mock_migrations, _mock_init, _mock_log, monkeypatch
    ):
        monkeypatch.setenv("APP_ENV", "production")
        mock_migrations.side_effect = RuntimeError("migration failed")

        with pytest.raises(RuntimeError, match="Failed to apply pending Alembic migrations"):
            db_module.register_db(self._app())

    @patch("backend.db.log_schema_version")
    @patch("backend.db.init_db")
    @patch("backend.db.apply_pending_migrations")
    def test_production_raises_when_bootstrap_fails(
        self, _mock_migrations, mock_init, _mock_log, monkeypatch
    ):
        monkeypatch.setenv("APP_ENV", "production")
        mock_init.side_effect = RuntimeError("missing password")

        with pytest.raises(RuntimeError, match="Failed to initialize database during startup"):
            db_module.register_db(self._app())

    @patch("backend.db.log_schema_version")
    @patch("backend.db.init_db")
    @patch("backend.db.apply_pending_migrations")
    def test_development_continues_when_migrations_fail(
        self, mock_migrations, mock_init, mock_log, monkeypatch
    ):
        monkeypatch.setenv("APP_ENV", "development")
        mock_migrations.side_effect = RuntimeError("migration failed")

        db_module.register_db(self._app())

        mock_init.assert_not_called()
        mock_log.assert_not_called()

    @patch("backend.db.log_schema_version")
    @patch("backend.db.init_db")
    @patch("backend.db.apply_pending_migrations")
    def test_testing_app_continues_even_in_production(
        self, mock_migrations, _mock_init, _mock_log, monkeypatch
    ):
        monkeypatch.setenv("APP_ENV", "production")
        mock_migrations.side_effect = RuntimeError("migration failed")

        db_module.register_db(self._app(testing=True))


class TestApplyPendingMigrationsErrors:
    def test_alembic_configuration_keeps_application_logging_enabled(self):
        logger = logging.getLogger("backend.db")
        logger.disabled = False
        config = Config(str(db_module.ALEMBIC_INI_PATH))
        config.set_main_option("script_location", str(db_module.ALEMBIC_SCRIPT_PATH))
        config.set_main_option("sqlalchemy.url", "postgresql://localhost/test")

        command.upgrade(config, "head", sql=True)

        assert logger.disabled is False

    def test_ini_script_location_resolves_to_bundled_scripts(self):
        config = Config(str(db_module.ALEMBIC_INI_PATH))

        configured = config.get_main_option("script_location")
        assert configured is not None
        assert Path(configured).resolve() == db_module.ALEMBIC_SCRIPT_PATH.resolve()

    def test_missing_alembic_ini_is_reported(self, monkeypatch, tmp_path):
        monkeypatch.setenv("DATABASE_URL", "postgresql://localhost/test")
        monkeypatch.setattr(db_module, "ALEMBIC_INI_PATH", tmp_path / "missing.ini")

        with pytest.raises(RuntimeError, match="Alembic config file missing"):
            db_module.apply_pending_migrations()

    def test_missing_alembic_script_directory_is_reported(self, monkeypatch, tmp_path):
        monkeypatch.setenv("DATABASE_URL", "postgresql://localhost/test")
        ini = tmp_path / "alembic.ini"
        ini.write_text("[alembic]\n", encoding="utf-8")
        monkeypatch.setattr(db_module, "ALEMBIC_INI_PATH", ini)
        monkeypatch.setattr(db_module, "ALEMBIC_SCRIPT_PATH", tmp_path / "missing")

        with pytest.raises(RuntimeError, match="Alembic script directory missing"):
            db_module.apply_pending_migrations()
