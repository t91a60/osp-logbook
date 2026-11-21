from datetime import UTC, datetime, timedelta


def test_private_responses_are_not_cached_when_debug_is_off(app, authenticated_client):
    app.config["DEBUG"] = False
    response = authenticated_client.get("/api/session")
    assert response.get_json() == {"user_id": "1", "csrf_token": "valid-csrf-token"}
    assert "no-store" in response.headers["Cache-Control"]
    assert "no-store" in authenticated_client.get("/sw.js").headers["Cache-Control"]
    assert "immutable" not in authenticated_client.get("/static/app.js").headers["Cache-Control"]
    revision = app.config["OSP_ASSET_REVISION"]
    versioned = authenticated_client.get(f"/static/app.js?v={revision}")
    assert "immutable" in versioned.headers["Cache-Control"]


def test_expired_api_session_is_not_a_login_redirect(authenticated_client):
    with authenticated_client.session_transaction() as session:
        session["session_started_at"] = (datetime.now(UTC) - timedelta(hours=9)).isoformat()
    response = authenticated_client.get("/api/session")
    assert response.status_code == 401
    assert response.get_json()["success"] is False
    assert "Location" not in response.headers


def test_malformed_csrf_is_a_validation_failure_not_a_server_error(authenticated_client):
    response = authenticated_client.post("/api/trips", data={"_csrf_token": "nieprawidłowy"})
    assert response.status_code == 403
    assert response.get_json()["code"] == "csrf_invalid"
