from unittest.mock import patch

import pytest

from app import create_app


@pytest.fixture()
def app():
    """Build the app lazily so importing this module runs no startup work."""
    with (
        patch("backend.db.apply_pending_migrations"),
        patch("backend.db.init_db"),
        patch("backend.db.log_schema_version"),
        patch("app.ensure_bootstrap_admin"),
    ):
        application = create_app()
    application.config["RATELIMIT_ENABLED"] = False
    yield application


def _test_client_with_secret(app):
    app.config["SECRET_KEY"] = app.config.get("SECRET_KEY") or "test-secret-key"
    return app.test_client()


def test_invalid_csrf_in_html_post_redirects_to_login(app):
    client = _test_client_with_secret(app)

    with client.session_transaction() as sess:
        sess["_csrf_token"] = "expected-token"

    response = client.post("/login", data={"_csrf_token": "wrong-token"})

    assert response.status_code == 302
    assert response.headers.get("Location", "").endswith("/login")


def test_invalid_csrf_in_ajax_post_returns_json_403(app):
    client = _test_client_with_secret(app)

    with client.session_transaction() as sess:
        sess["_csrf_token"] = "expected-token"

    response = client.post(
        "/login",
        data={"_csrf_token": "wrong-token"},
        headers={"Accept": "application/json"},
    )

    assert response.status_code == 403
    payload = response.get_json()
    assert payload is not None
    assert payload.get("success") is False
    assert payload.get("code") == "csrf_invalid"
