from unittest.mock import MagicMock, patch

import pytest
from flask import Flask

from backend.helpers import admin_required, is_current_user_admin


@pytest.fixture
def protected_admin_endpoint():
    app = Flask(__name__)
    app.secret_key = "test-admin-authorization"
    action = MagicMock(return_value="executed")
    app.add_url_rule("/protected", view_func=admin_required(action), endpoint="protected")
    app.add_url_rule("/login", view_func=lambda: "login", endpoint="login")
    client = app.test_client()
    with client.session_transaction() as sess:
        sess["user_id"] = 7
        sess["is_admin"] = True
    return client, action


@pytest.mark.parametrize("failure_at", ["connect", "cursor", "execute", "fetch", "close"])
def test_admin_db_failure_rejects_stale_privilege(protected_admin_endpoint, failure_at):
    client, action = protected_admin_endpoint
    with patch("backend.db.get_db") as get_db, patch("backend.db.get_cursor") as get_cursor:
        cursor = get_cursor.return_value
        cursor.fetchone.return_value = {"is_admin": True}
        failure = RuntimeError("database unavailable")
        if failure_at == "connect":
            get_db.side_effect = failure
        elif failure_at == "cursor":
            get_cursor.side_effect = failure
        else:
            getattr(
                cursor, {"execute": "execute", "fetch": "fetchone", "close": "close"}[failure_at]
            ).side_effect = failure

        response = client.get("/protected")

    assert response.status_code == 403
    action.assert_not_called()
    assert b"database unavailable" not in response.data
    with client.session_transaction() as sess:
        assert not sess.get("is_admin")


@pytest.mark.parametrize("row", [None, {"is_admin": False}, {}, {"is_admin": "false"}])
def test_admin_missing_or_revoked_privilege_is_denied(protected_admin_endpoint, row):
    client, action = protected_admin_endpoint
    with patch("backend.db.get_db"), patch("backend.db.get_cursor") as get_cursor:
        get_cursor.return_value.fetchone.return_value = row
        response = client.get("/protected")
    assert response.status_code == 403
    action.assert_not_called()
    with client.session_transaction() as sess:
        assert not sess.get("is_admin")


def test_admin_privilege_is_rechecked_on_each_request(protected_admin_endpoint):
    client, action = protected_admin_endpoint
    with patch("backend.db.get_db"), patch("backend.db.get_cursor") as get_cursor:
        cursor = get_cursor.return_value
        cursor.fetchone.side_effect = [{"is_admin": True}, {"is_admin": False}]
        assert client.get("/protected").status_code == 200
        assert client.get("/protected").status_code == 403
        assert cursor.execute.call_count == 2
        assert cursor.execute.call_args.args[1] == (7,)
    action.assert_called_once()


def test_admin_anonymous_request_does_not_access_database(protected_admin_endpoint):
    client, action = protected_admin_endpoint
    with client.session_transaction() as sess:
        sess.clear()
    with patch("backend.db.get_db") as get_db:
        response = client.get("/protected")
    assert response.status_code == 302
    assert response.headers["Location"].endswith("/login")
    get_db.assert_not_called()
    action.assert_not_called()


def test_role_check_without_user_id_clears_stale_admin_flag():
    app = Flask(__name__)
    app.secret_key = "test-admin-authorization"
    with app.test_request_context(), patch("backend.db.get_db") as get_db:
        from flask import session

        session["is_admin"] = True
        assert is_current_user_admin() is False
        assert "is_admin" not in session
        get_db.assert_not_called()
