"""Tests for backend/db.py — database utilities and health checks."""

from unittest.mock import MagicMock, patch

import psycopg2

from backend import db as db_module


class TestCheckDbHealth:
    """Test check_db_health() success and failure paths."""

    @patch("backend.db.get_cursor")
    @patch("backend.db.get_db")
    def test_healthy_db_returns_true(self, mock_get_db, mock_get_cursor, app):
        mock_conn = MagicMock()
        mock_get_db.return_value = mock_conn
        mock_cur = MagicMock()
        mock_get_cursor.return_value = mock_cur

        with app.test_request_context():
            result = db_module.check_db_health()

        assert result is True
        mock_cur.execute.assert_called_once_with("SELECT 1")
        mock_cur.close.assert_called_once()

    @patch("backend.db.get_cursor")
    @patch("backend.db.get_db")
    def test_unhealthy_db_returns_false(self, mock_get_db, mock_get_cursor, app):
        mock_conn = MagicMock()
        mock_get_db.return_value = mock_conn
        mock_get_cursor.side_effect = Exception("Connection refused")

        with app.test_request_context():
            result = db_module.check_db_health()

        assert result is False

    @patch("backend.db.get_cursor")
    @patch("backend.db.get_db")
    def test_query_failure_returns_false(self, mock_get_db, mock_get_cursor, app):
        mock_conn = MagicMock()
        mock_get_db.return_value = mock_conn
        mock_cur = MagicMock()
        mock_get_cursor.return_value = mock_cur
        mock_cur.execute.side_effect = psycopg2.OperationalError("timeout")

        with app.test_request_context():
            result = db_module.check_db_health()

        assert result is False


class TestGetCursor:
    """Test get_cursor returns a RealDictCursor."""

    def test_returns_cursor_with_factory(self):
        mock_conn = MagicMock()
        db_module.get_cursor(mock_conn)
        mock_conn.cursor.assert_called_once_with(cursor_factory=psycopg2.extras.RealDictCursor)


class TestCloseDb:
    """Test close_db teardown function."""

    def test_close_db_with_no_connection(self, app):
        """close_db is safe to call when no db in g."""
        with app.test_request_context():
            db_module.close_db(None)  # Should not raise

    @patch.object(db_module, "_db_pool", new=None)
    def test_close_db_without_pool_closes_connection(self, app):
        """If pool is None, connection is closed directly."""
        mock_conn = MagicMock()
        mock_conn.closed = False
        with app.test_request_context():
            from flask import g

            g.db = mock_conn
            db_module.close_db(None)
        mock_conn.close.assert_called()


class TestCreatePool:
    """Test _create_pool configuration."""

    @patch("backend.db.ThreadedConnectionPool")
    def test_pool_creation_with_defaults(self, mock_pool_cls, monkeypatch):
        monkeypatch.setenv("DATABASE_URL", "postgresql://localhost/test")
        monkeypatch.delenv("DB_POOL_MIN", raising=False)
        monkeypatch.delenv("DB_POOL_MAX", raising=False)
        db_module._create_pool()
        mock_pool_cls.assert_called_once()
        call_kwargs = mock_pool_cls.call_args[1]
        assert call_kwargs["minconn"] == 1
        assert call_kwargs["maxconn"] == 5
        assert call_kwargs["sslmode"] == "require"

    @patch("backend.db.ThreadedConnectionPool")
    def test_pool_honors_explicit_dsn_tls_mode(self, mock_pool_cls, monkeypatch):
        monkeypatch.setenv("DATABASE_URL", "postgresql://localhost/test?sslmode=verify-full")
        db_module._create_pool()
        assert mock_pool_cls.call_args.kwargs["sslmode"] == "verify-full"

    @patch("backend.db.ThreadedConnectionPool")
    def test_pool_maxconn_clamped_to_minconn(self, mock_pool_cls, monkeypatch):
        """If maxconn < minconn, maxconn is adjusted."""
        monkeypatch.setenv("DATABASE_URL", "postgresql://localhost/test")
        monkeypatch.setenv("DB_POOL_MIN", "5")
        monkeypatch.setenv("DB_POOL_MAX", "2")
        db_module._create_pool()
        call_kwargs = mock_pool_cls.call_args[1]
        assert call_kwargs["maxconn"] >= call_kwargs["minconn"]


class TestPoolResetAndCloseConcurrency:
    """D.7 — reset_pool() vs checked-out connections / close_db() reference read."""

    def test_close_db_falls_back_to_direct_close_when_pool_replaced(self, app):
        """Replaced/closed pool → putconn raises → connection closed directly."""
        pool = MagicMock()
        pool.putconn.side_effect = Exception("pool was reset")
        mock_conn = MagicMock()
        mock_conn.closed = False
        with patch.object(db_module, "_db_pool", new=pool), app.test_request_context():
            from flask import g

            g.db = mock_conn
            db_module.close_db(None)
        assert mock_conn.close.called

    def test_reset_pool_and_close_db_concurrent_no_deadlock(self, app, monkeypatch):
        """Parallel reset_pool() + close_db() terminate without deadlock."""
        import threading

        created: list = []

        def fake_create():
            pool = MagicMock()
            created.append(pool)
            return pool

        monkeypatch.setattr(db_module, "_create_pool", fake_create)
        monkeypatch.setattr(db_module, "_db_pool", None)

        errors: list = []

        def resetter():
            try:
                for _ in range(40):
                    db_module.reset_pool()
            except Exception as exc:  # pragma: no cover - guard for test failures
                errors.append(exc)

        def db_worker():
            try:
                for _ in range(40):
                    mock_conn = MagicMock()
                    mock_conn.closed = False
                    with app.test_request_context():
                        from flask import g

                        g.db = mock_conn
                        db_module.close_db(None)
            except Exception as exc:  # pragma: no cover - guard for test failures
                errors.append(exc)

        threads = []
        for _ in range(4):
            threads.append(threading.Thread(target=resetter))
            threads.append(threading.Thread(target=db_worker))
        for t in threads:
            t.start()
        for t in threads:
            t.join(timeout=20)

        assert not errors
        assert all(not t.is_alive() for t in threads)
        assert db_module._db_pool is not None
        assert len(created) >= 1
