"""Tests for /konto/2fa self-service (B.8) and admin 2FA reset."""

from unittest.mock import MagicMock, patch

import pyotp
from werkzeug.security import generate_password_hash


def _make_user(**overrides):
    user = {
        "id": 1,
        "username": "testuser",
        "password": generate_password_hash("correct-password"),
        "display_name": "Test User",
        "is_admin": False,
        "totp_secret": None,
        "totp_enabled": False,
    }
    user.update(overrides)
    return user


CSRF = "valid-csrf-token"


class TestTwoFaPage:
    @patch("backend.routes.auth.get_cursor")
    @patch("backend.routes.auth.get_db")
    def test_get_generates_secret_when_missing(
        self, mock_get_db, mock_get_cursor, authenticated_client
    ):
        """B.8 — GET /konto/2fa bez sekretu generuje i zapisuje go do DB."""
        mock_conn = MagicMock()
        mock_get_db.return_value = mock_conn
        mock_cur = MagicMock()
        mock_get_cursor.return_value = mock_cur
        mock_cur.fetchone.return_value = _make_user()  # bez totp_secret

        resp = authenticated_client.get("/konto/2fa")

        assert resp.status_code == 200
        body = resp.get_data(as_text=True)
        assert "Klucz:" in body
        assert "data:image/svg+xml;base64," in body
        # Sekret wygenerowany i zapisany do DB.
        update_calls = [
            c
            for c in mock_cur.execute.call_args_list
            if c.args[0].startswith("UPDATE users SET totp_secret")
        ]
        assert update_calls, "oczekiwano zapisania wygenerowanego sekretu"

    @patch("backend.routes.auth.get_cursor")
    @patch("backend.routes.auth.get_db")
    def test_get_renders_enabled_state(self, mock_get_db, mock_get_cursor, authenticated_client):
        """B.8 — dla aktywnej 2FA pokazywany jest panel wyłączania."""
        mock_conn = MagicMock()
        mock_get_db.return_value = mock_conn
        mock_cur = MagicMock()
        mock_get_cursor.return_value = mock_cur
        mock_cur.fetchone.return_value = _make_user(
            totp_secret=pyotp.random_base32(), totp_enabled=True
        )

        resp = authenticated_client.get("/konto/2fa")

        assert resp.status_code == 200
        body = resp.get_data(as_text=True)
        assert "Wyłącz 2FA" in body
        assert 'name="action" value="disable"' in body
        assert 'name="totp_code"' in body
        assert "otpauth://" not in body
        assert "data:image/svg+xml;base64," not in body


class TestTwoFaEnable:
    @patch("backend.routes.auth.AuditService.log")
    @patch("backend.routes.auth.get_cursor")
    @patch("backend.routes.auth.get_db")
    def test_enable_with_valid_code(
        self, mock_get_db, mock_get_cursor, mock_audit, authenticated_client
    ):
        secret = pyotp.random_base32()
        mock_conn = MagicMock()
        mock_get_db.return_value = mock_conn
        mock_cur = MagicMock()
        mock_get_cursor.return_value = mock_cur
        mock_cur.fetchone.return_value = _make_user(totp_secret=secret)

        resp = authenticated_client.post(
            "/konto/2fa",
            data={
                "_csrf_token": CSRF,
                "action": "enable",
                "twofa_code": pyotp.totp.TOTP(secret).now(),
            },
        )

        assert resp.status_code == 302
        mock_conn.commit.assert_called()
        enabled_calls = [
            c for c in mock_cur.execute.call_args_list if "SET totp_enabled = TRUE" in c.args[0]
        ]
        assert enabled_calls
        mock_audit.assert_called_once()
        assert "2FA" in mock_audit.call_args.args[0]

    @patch("backend.routes.auth.AuditService.log")
    @patch("backend.routes.auth.get_cursor")
    @patch("backend.routes.auth.get_db")
    def test_enable_with_wrong_code_rejected(
        self, mock_get_db, mock_get_cursor, mock_audit, authenticated_client
    ):
        secret = pyotp.random_base32()
        mock_conn = MagicMock()
        mock_get_db.return_value = mock_conn
        mock_cur = MagicMock()
        mock_get_cursor.return_value = mock_cur
        mock_cur.fetchone.return_value = _make_user(totp_secret=secret)

        resp = authenticated_client.post(
            "/konto/2fa",
            data={"_csrf_token": CSRF, "action": "enable", "twofa_code": "000000"},
        )

        assert resp.status_code == 302
        mock_conn.commit.assert_not_called()
        mock_audit.assert_not_called()


class TestTwoFaDisable:
    @patch("backend.routes.auth.AuditService.log")
    @patch("backend.routes.auth.get_cursor")
    @patch("backend.routes.auth.get_db")
    def test_disable_requires_correct_password(
        self, mock_get_db, mock_get_cursor, mock_audit, authenticated_client
    ):
        mock_conn = MagicMock()
        mock_get_db.return_value = mock_conn
        mock_cur = MagicMock()
        mock_get_cursor.return_value = mock_cur
        mock_cur.fetchone.return_value = _make_user(
            totp_secret=pyotp.random_base32(), totp_enabled=True
        )

        with patch("backend.routes.auth._verify_totp", return_value=True):
            resp = authenticated_client.post(
                "/konto/2fa",
                data={
                    "_csrf_token": CSRF,
                    "action": "disable",
                    "password": "correct-password",
                    "totp_code": "123456",
                },
            )

        assert resp.status_code == 302
        mock_conn.commit.assert_called()
        cleared = [
            c for c in mock_cur.execute.call_args_list if "SET totp_secret = NULL" in c.args[0]
        ]
        assert cleared
        mock_audit.assert_called_once()

    @patch("backend.routes.auth.AuditService.log")
    @patch("backend.routes.auth.get_cursor")
    @patch("backend.routes.auth.get_db")
    def test_disable_with_wrong_password_rejected(
        self, mock_get_db, mock_get_cursor, mock_audit, authenticated_client
    ):
        mock_conn = MagicMock()
        mock_get_db.return_value = mock_conn
        mock_cur = MagicMock()
        mock_get_cursor.return_value = mock_cur
        mock_cur.fetchone.return_value = _make_user(
            totp_secret=pyotp.random_base32(), totp_enabled=True
        )

        resp = authenticated_client.post(
            "/konto/2fa",
            data={"_csrf_token": CSRF, "action": "disable", "password": "bad-password"},
        )

        assert resp.status_code == 302
        mock_conn.commit.assert_not_called()
        mock_audit.assert_not_called()


class TestAdminReset2Fa:
    @patch("backend.routes.admin.AuditService.log")
    @patch("backend.routes.admin.get_cursor")
    @patch("backend.routes.admin.get_db")
    def test_admin_can_reset_2fa(self, mock_get_db, mock_get_cursor, mock_audit, admin_client):
        """Reset 2FA po utracie urządzenia — wymaga uprawnień admina."""
        mock_conn = MagicMock()
        mock_get_db.return_value = mock_conn
        mock_cur = MagicMock()
        mock_get_cursor.return_value = mock_cur
        mock_cur.fetchone.return_value = {"username": "konto"}

        resp = admin_client.post(
            "/uzytkownicy",
            data={"_csrf_token": CSRF, "action": "reset_2fa", "uid": "7"},
        )

        assert resp.status_code == 302
        mock_conn.commit.assert_called()
        reset_calls = [
            c
            for c in mock_cur.execute.call_args_list
            if "totp_secret = NULL" in c.args[0] and "WHERE id = %s" in c.args[0]
        ]
        assert reset_calls
        assert reset_calls[0].args[1] == (7,)
        mock_audit.assert_called_once()

    @patch("backend.routes.admin.get_cursor")
    @patch("backend.routes.admin.get_db")
    def test_reset_2fa_missing_target_no_db_write(self, mock_get_db, mock_get_cursor, admin_client):
        mock_conn = MagicMock()
        mock_get_db.return_value = mock_conn
        mock_cur = MagicMock()
        mock_get_cursor.return_value = mock_cur
        mock_cur.fetchone.return_value = None  # brak użytkownika

        resp = admin_client.post(
            "/uzytkownicy",
            data={"_csrf_token": CSRF, "action": "reset_2fa", "uid": "7"},
        )

        assert resp.status_code == 302
        mock_conn.commit.assert_not_called()

    def test_reset_2fa_requires_admin(self, authenticated_client, admin_client):
        """Zwykły użytkownik nie ma dostępu do /uzytkownicy."""
        mock_conn = MagicMock()
        mock_cur = MagicMock()
        mock_cur.fetchone.return_value = {"is_admin": False}
        with (
            patch("backend.db.get_db", return_value=mock_conn),
            patch("backend.db.get_cursor", return_value=mock_cur),
        ):
            resp = authenticated_client.post(
                "/uzytkownicy",
                data={"_csrf_token": CSRF, "action": "reset_2fa", "uid": "7"},
            )
        assert resp.status_code == 403
