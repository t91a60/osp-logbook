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
        mock_cur.rowcount = 1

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
        # The write is conditional on the verified pending secret.
        assert "totp_secret = %s" in enabled_calls[0].args[0]
        assert "NOT totp_enabled" in enabled_calls[0].args[0]
        assert enabled_calls[0].args[1] == (1, secret)
        mock_audit.assert_called_once()
        assert "2FA" in mock_audit.call_args.args[0]

    @patch("backend.routes.auth.AuditService.log")
    @patch("backend.routes.auth.get_cursor")
    @patch("backend.routes.auth.get_db")
    def test_enable_fails_when_the_secret_was_invalidated_meanwhile(
        self, mock_get_db, mock_get_cursor, mock_audit, authenticated_client
    ):
        secret = pyotp.random_base32()
        mock_conn = MagicMock()
        mock_get_db.return_value = mock_conn
        mock_cur = MagicMock()
        mock_get_cursor.return_value = mock_cur
        mock_cur.fetchone.return_value = _make_user(totp_secret=secret)
        mock_cur.rowcount = 0  # an administrator cleared the secret after verification

        resp = authenticated_client.post(
            "/konto/2fa",
            data={
                "_csrf_token": CSRF,
                "action": "enable",
                "twofa_code": pyotp.totp.TOTP(secret).now(),
            },
        )

        assert resp.status_code == 302
        mock_conn.commit.assert_not_called()
        mock_conn.rollback.assert_called()
        mock_audit.assert_not_called()
        with authenticated_client.session_transaction() as sess:
            flashed = [m for _cat, m in sess.get("_flashes", [])]
        assert any("unieważniona" in m for m in flashed)
        assert not any("włączona" in m for m in flashed)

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


def _token(client, uid, secret, enabled):
    from backend.routes.admin import enrollment_token

    with client.application.app_context():
        return enrollment_token(uid, secret, enabled)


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
        mock_cur.fetchone.return_value = {
            "username": "konto",
            "totp_secret": "SECRET",
            "totp_enabled": True,
        }

        resp = admin_client.post(
            "/uzytkownicy",
            data={
                "_csrf_token": CSRF,
                "action": "reset_2fa",
                "uid": "7",
                "enrollment_token": _token(admin_client, 7, "SECRET", True),
            },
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


class TestReset2FaStaleForm:
    """The reset form is bound to the enrollment the administrator saw."""

    def _post(self, client, mock_get_cursor, row, token):
        mock_cur = MagicMock()
        mock_get_cursor.return_value = mock_cur
        mock_cur.fetchone.return_value = row
        data = {"_csrf_token": CSRF, "action": "reset_2fa", "uid": "7"}
        if token is not None:
            data["enrollment_token"] = token
        resp = client.post("/uzytkownicy", data=data, follow_redirects=False)
        return resp, mock_cur

    @patch("backend.routes.admin.AuditService.log")
    @patch("backend.routes.admin.get_cursor")
    @patch("backend.routes.admin.get_db")
    def test_reenrolled_account_is_not_reset_by_stale_form(
        self, mock_get_db, mock_get_cursor, mock_audit, admin_client
    ):
        stale = _token(admin_client, 7, "OLD-SECRET", True)
        current = {"username": "konto", "totp_secret": "NEW-SECRET", "totp_enabled": True}

        resp, cur = self._post(admin_client, mock_get_cursor, current, stale)

        assert resp.status_code == 302
        assert not [c for c in cur.execute.call_args_list if "totp_secret = NULL" in c.args[0]]
        mock_get_db.return_value.commit.assert_not_called()
        mock_get_db.return_value.rollback.assert_called()
        mock_audit.assert_not_called()
        with admin_client.session_transaction() as sess:
            flashed = [m for _cat, m in sess.get("_flashes", [])]
        assert any("zmienił się" in m and "potwierdź reset jeszcze raz" in m for m in flashed)

    @patch("backend.routes.admin.AuditService.log")
    @patch("backend.routes.admin.get_cursor")
    @patch("backend.routes.admin.get_db")
    def test_non_ascii_token_is_rejected_gracefully(
        self, mock_get_db, mock_get_cursor, mock_audit, admin_client
    ):
        row = {"username": "konto", "totp_secret": "S", "totp_enabled": True}

        resp, cur = self._post(admin_client, mock_get_cursor, row, "zażółć-token-ąęść")

        assert resp.status_code == 302  # flash + redirect, not a 500
        assert not [c for c in cur.execute.call_args_list if "totp_secret = NULL" in c.args[0]]
        mock_get_db.return_value.commit.assert_not_called()
        mock_get_db.return_value.rollback.assert_called()
        mock_audit.assert_not_called()

    @patch("backend.routes.admin.get_cursor")
    @patch("backend.routes.admin.get_db")
    def test_missing_token_is_rejected(self, mock_get_db, mock_get_cursor, admin_client):
        row = {"username": "konto", "totp_secret": "S", "totp_enabled": True}

        _resp, cur = self._post(admin_client, mock_get_cursor, row, None)

        assert not [c for c in cur.execute.call_args_list if "totp_secret = NULL" in c.args[0]]
        mock_get_db.return_value.commit.assert_not_called()

    @patch("backend.routes.admin.get_cursor")
    @patch("backend.routes.admin.get_db")
    def test_token_does_not_expose_secret_and_tracks_state(
        self, mock_get_db, mock_get_cursor, admin_client
    ):
        enabled = _token(admin_client, 7, "JBSWY3DPEHPK3PXP", True)
        assert "JBSWY3DPEHPK3PXP" not in enabled
        assert enabled != _token(admin_client, 7, "JBSWY3DPEHPK3PXQ", True)
        assert enabled != _token(admin_client, 7, None, False)
        assert enabled != _token(admin_client, 8, "JBSWY3DPEHPK3PXP", True)

    @patch("backend.routes.admin.AuditService.log")
    @patch("backend.routes.admin.get_cursor")
    @patch("backend.routes.admin.get_db")
    def test_pending_secret_can_be_invalidated_with_its_token(
        self, mock_get_db, mock_get_cursor, mock_audit, admin_client
    ):
        row = {"username": "konto", "totp_secret": "PENDING-SECRET", "totp_enabled": False}

        resp, cur = self._post(
            admin_client, mock_get_cursor, row, _token(admin_client, 7, "PENDING-SECRET", False)
        )

        assert resp.status_code == 302
        locked = [c for c in cur.execute.call_args_list if "FOR UPDATE" in c.args[0]]
        assert locked
        assert [c for c in cur.execute.call_args_list if "totp_secret = NULL" in c.args[0]]
        mock_get_db.return_value.commit.assert_called()
        mock_audit.assert_called_once()

    @patch("backend.routes.admin.get_cursor")
    @patch("backend.routes.admin.get_db")
    def test_stale_token_does_not_clear_a_secret_that_changed(
        self, mock_get_db, mock_get_cursor, admin_client
    ):
        row = {"username": "konto", "totp_secret": "NEWER-SECRET", "totp_enabled": False}

        _resp, cur = self._post(
            admin_client, mock_get_cursor, row, _token(admin_client, 7, "PENDING-SECRET", False)
        )

        assert not [c for c in cur.execute.call_args_list if "totp_secret = NULL" in c.args[0]]
        mock_get_db.return_value.commit.assert_not_called()

    @patch("backend.routes.admin.get_cursor")
    @patch("backend.routes.admin.get_db")
    def test_users_page_offers_reset_for_pending_secret_without_exposing_it(
        self, mock_get_db, mock_get_cursor, admin_client
    ):
        mock_cur = MagicMock()
        mock_get_cursor.return_value = mock_cur
        base = {"is_admin": False, "totp_enabled": False}
        mock_cur.fetchall.return_value = [
            {
                **base,
                "id": 7,
                "username": "oczekuje",
                "display_name": "A",
                "totp_secret": "PENDINGSECRETXYZ",
            },
            {**base, "id": 8, "username": "bez2fa", "display_name": "B", "totp_secret": None},
        ]

        html = admin_client.get("/uzytkownicy").get_data(as_text=True)

        assert _token(admin_client, 7, "PENDINGSECRETXYZ", False) in html
        assert "PENDINGSECRETXYZ" not in html
        assert "Unieważnij sekret 2FA" in html
        assert (
            html.count('name="action" value="reset_2fa"') == 1
        )  # none for the account without a secret

    @patch("backend.routes.admin.get_cursor")
    @patch("backend.routes.admin.get_db")
    def test_users_page_embeds_token_but_not_secret(
        self, mock_get_db, mock_get_cursor, admin_client
    ):
        mock_cur = MagicMock()
        mock_get_cursor.return_value = mock_cur
        mock_cur.fetchall.return_value = [
            {
                "id": 7,
                "username": "konto",
                "display_name": "Konto",
                "is_admin": False,
                "totp_enabled": True,
                "totp_secret": "JBSWY3DPEHPK3PXP",
            }
        ]

        html = admin_client.get("/uzytkownicy").get_data(as_text=True)

        assert _token(admin_client, 7, "JBSWY3DPEHPK3PXP", True) in html
        assert "JBSWY3DPEHPK3PXP" not in html
