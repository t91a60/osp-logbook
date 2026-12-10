from unittest.mock import patch


def test_deprecated_xss_protection_header_is_not_sent(authenticated_client):
    response = authenticated_client.get("/api/session")

    assert "X-XSS-Protection" not in response.headers
    assert "Content-Security-Policy" in response.headers


def _delete_trip(client, referer):
    with client.session_transaction() as sess:
        csrf = sess["_csrf_token"]
    return client.post(
        "/wyjazdy/19/usun",
        data={"_csrf_token": csrf},
        headers={"Referer": referer},
    )


@patch("backend.routes.trips.AuditService.log")
@patch("backend.routes.trips.UseCaseFactory.get_trip_repo")
def test_trip_delete_does_not_follow_external_referer(
    mock_get_repo,
    mock_audit,
    authenticated_client,
):
    response = _delete_trip(authenticated_client, "https://evil.example/phish")

    assert response.status_code == 302
    assert response.headers["Location"] == "/wyjazdy"


@patch("backend.routes.trips.AuditService.log")
@patch("backend.routes.trips.UseCaseFactory.get_trip_repo")
def test_trip_delete_follows_same_origin_referer(
    mock_get_repo,
    mock_audit,
    authenticated_client,
):
    referer = "http://localhost/wyjazdy?page=2"

    response = _delete_trip(authenticated_client, referer)

    assert response.status_code == 302
    assert response.headers["Location"] == referer


@patch("backend.routes.trips.AuditService.log")
@patch("backend.routes.trips.UseCaseFactory.get_trip_repo")
def test_trip_delete_survives_a_malformed_referer(
    mock_get_repo,
    mock_audit,
    authenticated_client,
):
    # urlsplit raises ValueError for an unbalanced IPv6 bracket; the completed
    # delete must still redirect safely instead of ending in a 500.
    response = _delete_trip(authenticated_client, "http://[::1/wyjazdy")

    assert response.status_code == 302
    assert response.headers["Location"] == "/wyjazdy"
