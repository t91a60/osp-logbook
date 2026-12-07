"""Tests for backend/routes/auth.py — login/logout, lockout (B.7) i MFA (B.8)."""

from unittest.mock import MagicMock, patch

import pyotp
from werkzeug.security import generate_password_hash

from backend.infrastructure.cache.redis_cache import MISSING
from backend.services.cache_service import cache

TEST_USER = {
    "id": 42,
    "username": "testuser",
    "password": generate_password_hash("correct-password"),
    "display_name": "Test User",
    "is_admin": False,
    "totp_secret": None,
    "totp_enabled": False,
}


def _auth_user(**overrides):
    user = dict(TEST_USER)
    user.update(overrides)
    return user


class TestLoginRoute:
    def test_login_page_renders(self, client):
        """GET /login returns 200 with login page."""
        response = client.get("/login")
        assert response.status_code == 200

    def test_already_logged_in_redirects_to_dashboard(self, authenticated_client):
        """If already logged in, GET /login redirects to dashboard."""
        response = authenticated_client.get("/login")
        assert response.status_code == 302
        assert "/" in response.headers.get("Location", "")

    @patch("backend.routes.auth.get_cursor")
    @patch("backend.routes.auth.get_db")
    def test_successful_login_sets_session(self, mock_get_db, mock_get_cursor, client):
        """Successful login populates session and redirects to dashboard."""
        # Set up CSRF
        with client.session_transaction() as sess:
            sess["_csrf_token"] = "token123"

        # Mock DB to return a valid user
        mock_conn = MagicMock()
        mock_get_db.return_value = mock_conn
        mock_cur = MagicMock()
        mock_get_cursor.return_value = mock_cur
        mock_cur.fetchone.return_value = _auth_user()

        response = client.post(
            "/login",
            data={
                "_csrf_token": "token123",
                "username": "testuser",
                "password": "correct-password",
            },
        )

        assert response.status_code == 302
        with client.session_transaction() as sess:
            assert sess["user_id"] == 42
            assert sess["username"] == "testuser"
            assert sess["display_name"] == "Test User"
            assert sess["is_admin"] is False
            assert "_csrf_token" in sess
            assert "session_started_at" in sess

    @patch("backend.routes.auth.get_cursor")
    @patch("backend.routes.auth.get_db")
    def test_session_is_regenerated_after_login(self, mock_get_db, mock_get_cursor, client):
        """B.3 — login nie przejmuje starego stanu sesji (anti session fixation)."""
        with client.session_transaction() as sess:
            sess["_csrf_token"] = "token123"
            sess["injected_marker"] = "attacker-value"

        mock_conn = MagicMock()
        mock_get_db.return_value = mock_conn
        mock_cur = MagicMock()
        mock_get_cursor.return_value = mock_cur
        mock_cur.fetchone.return_value = _auth_user()

        response = client.post(
            "/login",
            data={
                "_csrf_token": "token123",
                "username": "testuser",
                "password": "correct-password",
            },
        )

        assert response.status_code == 302
        with client.session_transaction() as sess:
            assert sess["user_id"] == 42
            assert sess["_csrf_token"] != "token123"  # token przekręcony
            assert "injected_marker" not in sess  # obcy stan usunięty
            assert "session_started_at" in sess

    @patch("backend.routes.auth.get_cursor")
    @patch("backend.routes.auth.get_db")
    def test_failed_login_shows_error(self, mock_get_db, mock_get_cursor, client):
        """Wrong password shows error flash message."""
        with client.session_transaction() as sess:
            sess["_csrf_token"] = "token123"

        mock_conn = MagicMock()
        mock_get_db.return_value = mock_conn
        mock_cur = MagicMock()
        mock_get_cursor.return_value = mock_cur
        mock_cur.fetchone.return_value = _auth_user()

        response = client.post(
            "/login",
            data={
                "_csrf_token": "token123",
                "username": "testuser",
                "password": "wrong-password",
            },
        )

        # Should re-render login page (200), not redirect to dashboard
        assert response.status_code == 200

    @patch("backend.routes.auth.get_cursor")
    @patch("backend.routes.auth.get_db")
    def test_nonexistent_user_shows_error(self, mock_get_db, mock_get_cursor, client):
        """Login attempt with nonexistent user shows error."""
        with client.session_transaction() as sess:
            sess["_csrf_token"] = "token123"

        mock_conn = MagicMock()
        mock_get_db.return_value = mock_conn
        mock_cur = MagicMock()
        mock_get_cursor.return_value = mock_cur
        mock_cur.fetchone.return_value = None  # User not found

        response = client.post(
            "/login",
            data={
                "_csrf_token": "token123",
                "username": "ghost",
                "password": "doesntmatter",
            },
        )

        assert response.status_code == 200


class TestAdminRepairRemoved:
    """B.9 — user o nazwie 'admin' bez flagi is_admin NIE jest auto-proowane."""

    @patch("backend.routes.auth.AuditService.log")
    @patch("backend.routes.auth.get_cursor")
    @patch("backend.routes.auth.get_db")
    def test_admin_username_not_auto_promoted(
        self, mock_get_db, mock_get_cursor, mock_audit_log, client
    ):
        with client.session_transaction() as sess:
            sess["_csrf_token"] = "token123"

        mock_conn = MagicMock()
        mock_get_db.return_value = mock_conn
        mock_cur = MagicMock()
        mock_get_cursor.return_value = mock_cur
        mock_cur.fetchone.return_value = _auth_user(
            id=1, username="admin", display_name="Admin", is_admin=False
        )

        response = client.post(
            "/login",
            data={
                "_csrf_token": "token123",
                "username": "admin",
                "password": "correct-password",
            },
        )

        assert response.status_code == 302
        with client.session_transaction() as sess:
            assert sess["is_admin"] is False
        # Brak jakichkolwiek wpisów "Autonaprawa" i brak UPDATE na DB.
        mock_audit_log.assert_not_called()
        assert mock_cur.execute.call_count == 1  # tylko SELECT przez get_cursor


class TestLoginLockout:
    """B.7 — blokada konta po zbyt wielu nieudanych próbach."""

    def _attempt(self, client, username, password, user, csrf="token123", ip=None):
        with client.session_transaction() as sess:
            sess["_csrf_token"] = csrf
        extra = {"environ_base": {"REMOTE_ADDR": ip}} if ip else {}
        with (
            patch("backend.routes.auth.get_db") as mock_get_db,
            patch("backend.routes.auth.get_cursor") as mock_get_cursor,
        ):
            mock_conn = MagicMock()
            mock_get_db.return_value = mock_conn
            mock_cur = MagicMock()
            mock_get_cursor.return_value = mock_cur
            mock_cur.fetchone.return_value = user
            return client.post(
                "/login",
                data={
                    "_csrf_token": csrf,
                    "username": username,
                    "password": password,
                },
                **extra,
            )

    def test_account_locks_after_max_attempts(self, client, app):
        username = "lockuser"
        cache.delete(_lockout_key(username))

        user = _auth_user(username=username)
        # Wyczerpujemy limit nieudanych prób.
        for _ in range(5):
            resp = self._attempt(client, username, "wrong-password", user)
            assert resp.status_code == 200

        # Poprawne hasło nie pomaga — konto zablokowane.
        resp = self._attempt(client, username, "correct-password", user)
        assert resp.status_code == 200
        assert not resp.headers.get("Location")
        assert _lockout_count(username) >= 5

        cache.delete(_lockout_key(username))

    def test_successful_login_resets_lockout_counter(self, client, app):
        username = "resetuser"
        cache.delete(_lockout_key(username))

        user = _auth_user(username=username)
        # Trzy nieudane próby poniżej progu.
        for _ in range(3):
            self._attempt(client, username, "wrong-password", user)

        # Poprawne hasło — sukces i wyczyszczenie licznika.
        resp = self._attempt(client, username, "correct-password", user)
        assert resp.status_code == 302
        assert _lockout_count(username) == 0

    def test_unknown_username_not_recorded_in_lockout(self, client):
        """B.7 — boty próbujące nieistniejących userów nie zaśmiecają cache."""
        username = "ghostuser"
        cache.delete(_lockout_key(username))

        for _ in range(3):
            self._attempt(client, username, "whatever", None)

        assert _lockout_count(username) == 0

    def test_locked_account_does_not_keep_incrementing(self, client, app):
        """Po przekroczeniu progu kolejne próby są odrzucane bez podbijania licznika."""
        username = "lockuser2"
        cache.delete(_lockout_key(username))
        user = _auth_user(username=username)

        for _ in range(5):
            self._attempt(client, username, "wrong-password", user)
        assert _lockout_count(username) == 5

        resp = self._attempt(client, username, "wrong-password", user)

        assert resp.status_code == 200
        # Blokada sprawdzana przed weryfikacją hasła: licznik nie rośnie dalej.
        assert _lockout_count(username) == 5
        cache.delete(_lockout_key(username))

    def test_lockout_is_scoped_to_client_ip(self, client, app):
        """Blokada jednego adresu nie blokuje konta dla innych adresów."""
        username = "iplockuser"
        for ip in ("10.0.0.1", "10.0.0.2"):
            cache.delete(_lockout_key(username, ip))
        user = _auth_user(username=username)

        for _ in range(5):
            self._attempt(client, username, "wrong-password", user, ip="10.0.0.1")
        assert _lockout_count(username, "10.0.0.1") >= 5

        resp = self._attempt(client, username, "correct-password", user, ip="10.0.0.2")

        assert resp.status_code == 302
        assert _lockout_count(username, "10.0.0.2") == 0
        # Licznik zablokowanego adresu pozostaje nietknięty.
        assert _lockout_count(username, "10.0.0.1") >= 5
        cache.delete(_lockout_key(username, "10.0.0.1"))

    def test_successful_login_clears_only_own_ip_counter(self, client, app):
        username = "ipresetuser"
        for ip in ("10.0.0.1", "10.0.0.2"):
            cache.delete(_lockout_key(username, ip))
        user = _auth_user(username=username)

        for _ in range(3):
            self._attempt(client, username, "wrong-password", user, ip="10.0.0.1")
        self._attempt(client, username, "wrong-password", user, ip="10.0.0.2")

        resp = self._attempt(client, username, "correct-password", user, ip="10.0.0.1")

        assert resp.status_code == 302
        assert _lockout_count(username, "10.0.0.1") == 0
        assert _lockout_count(username, "10.0.0.2") == 1
        cache.delete(_lockout_key(username, "10.0.0.2"))


class TestMfaLogin:
    """B.8 — dwuetapowe logowanie TOTP."""

    def _setup_login(self, client, user, csrf="token123"):
        with (
            patch("backend.routes.auth.get_db") as mock_get_db,
            patch("backend.routes.auth.get_cursor") as mock_get_cursor,
        ):
            mock_conn = MagicMock()
            mock_get_db.return_value = mock_conn
            mock_cur = MagicMock()
            mock_get_cursor.return_value = mock_cur
            mock_cur.fetchone.return_value = user
            with client.session_transaction() as sess:
                sess["_csrf_token"] = csrf
            first = client.post(
                "/login",
                data={
                    "_csrf_token": csrf,
                    "username": user["username"],
                    "password": "correct-password",
                },
            )
        # Po udanym kroku 1 token CSRF jest rotowany w after_request — zwracamy nowy.
        with client.session_transaction() as sess:
            return first, sess["_csrf_token"]

    def test_mfa_user_sees_second_step(self, client):
        secret = pyotp.random_base32()
        user = _auth_user(username="totpuser", totp_secret=secret, totp_enabled=True)

        resp, _ = self._setup_login(client, user)

        # Strona logowania (krok 2) zwrócona, bez ustanowionej sesji.
        assert resp.status_code == 200
        assert "twofa_code" in resp.get_data(as_text=True)
        with client.session_transaction() as sess:
            assert sess.get("mfa_pending_uid") == user["id"]
            assert "user_id" not in sess

    def test_mfa_valid_code_logs_in(self, client, app):
        secret = pyotp.random_base32()
        username = "totpok"
        cache.delete(_lockout_key(username))
        user = _auth_user(username=username, totp_secret=secret, totp_enabled=True)

        _, fresh_csrf = self._setup_login(client, user)
        code = pyotp.totp.TOTP(secret).now()

        # Krok 2 — poprawny kod.
        with (
            patch("backend.routes.auth.get_db") as mock_get_db,
            patch("backend.routes.auth.get_cursor") as mock_get_cursor,
        ):
            mock_conn = MagicMock()
            mock_get_db.return_value = mock_conn
            mock_cur = MagicMock()
            mock_get_cursor.return_value = mock_cur
            mock_cur.fetchone.return_value = user
            resp = client.post(
                "/login",
                data={"_csrf_token": fresh_csrf, "twofa_code": code},
            )

        assert resp.status_code == 302
        with client.session_transaction() as sess:
            assert sess["user_id"] == user["id"]
            assert "mfa_pending_uid" not in sess
        cache.delete(_lockout_key(username))

    def test_mfa_wrong_code_keeps_password_session(self, client):
        secret = pyotp.random_base32()
        username = "totpbad"
        cache.delete(_lockout_key(username))
        user = _auth_user(username=username, totp_secret=secret, totp_enabled=True)

        _, fresh_csrf = self._setup_login(client, user)

        with (
            patch("backend.routes.auth.get_db") as mock_get_db,
            patch("backend.routes.auth.get_cursor") as mock_get_cursor,
        ):
            mock_conn = MagicMock()
            mock_get_db.return_value = mock_conn
            mock_cur = MagicMock()
            mock_get_cursor.return_value = mock_cur
            mock_cur.fetchone.return_value = user
            resp = client.post(
                "/login",
                data={"_csrf_token": fresh_csrf, "twofa_code": "000000"},
            )

        assert resp.status_code == 200
        with client.session_transaction() as sess:
            assert sess.get("mfa_pending_uid") == user["id"]
            assert "user_id" not in sess
        # Nieprawidłowy kod podbija licznik blokady.
        assert _lockout_count(username) >= 1
        cache.delete(_lockout_key(username))

    def test_password_reset_between_steps_requires_relogin(self, client):
        """Krok 2 nie może wydać sesji dla hasła, którego nikt nie sprawdził."""
        secret = pyotp.random_base32()
        username = "totpreset"
        cache.delete(_lockout_key(username))
        user = _auth_user(username=username, totp_secret=secret, totp_enabled=True)

        _, fresh_csrf = self._setup_login(client, user)
        changed = _auth_user(
            username=username,
            totp_secret=secret,
            totp_enabled=True,
            password=generate_password_hash("new-password"),
        )

        with (
            patch("backend.routes.auth.get_db") as mock_get_db,
            patch("backend.routes.auth.get_cursor") as mock_get_cursor,
        ):
            mock_get_db.return_value = MagicMock()
            mock_cur = MagicMock()
            mock_get_cursor.return_value = mock_cur
            mock_cur.fetchone.return_value = changed
            resp = client.post(
                "/login",
                data={
                    "_csrf_token": fresh_csrf,
                    "twofa_code": pyotp.totp.TOTP(secret).now(),
                },
            )

        assert resp.status_code == 200
        with client.session_transaction() as sess:
            assert "user_id" not in sess
            assert "mfa_pending_uid" not in sess
        cache.delete(_lockout_key(username))


def _lockout_key(username, ip="127.0.0.1"):
    return f"login_fail:{username}:{ip}"


def _lockout_count(username, ip="127.0.0.1"):
    value = cache.get(_lockout_key(username, ip))
    return 0 if value is MISSING else int(value)


class TestLogoutRoute:
    def test_logout_clears_session(self, authenticated_client):
        """Logging out clears the session and redirects to login."""
        response = authenticated_client.post("/logout", data={"_csrf_token": "valid-csrf-token"})
        assert response.status_code == 302
        assert "/login" in response.headers.get("Location", "")

        with authenticated_client.session_transaction() as sess:
            assert "user_id" not in sess
            assert "username" not in sess

    def test_logout_when_not_logged_in(self, client):
        """Logging out without a session still redirects to login."""
        response = client.post("/logout")
        assert response.status_code == 302
        assert "/login" in response.headers.get("Location", "")
