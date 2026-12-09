"""The HTML and JSON search endpoints must share one query and one row shape."""

from datetime import date
from unittest.mock import MagicMock, patch

TRIPS = [
    {
        "type": "trip",
        "id": 1,
        "date": date(2026, 1, 2),
        "driver": "Jan",
        "description": "Alarm pożarowy",
        "notes": "Wyjazd do pożaru",
        "vname": "GBA 1",
    }
]
FUEL = [
    {
        "type": "fuel",
        "id": 2,
        "date": date(2026, 1, 3),
        "driver": "Anna",
        "description": "Tankowanie po alarmie",
        "notes": "Tankowanie po alarmie",
        "vname": "GBA 1",
    }
]
MAINTENANCE = [
    {
        "type": "maintenance",
        "id": 3,
        "date": date(2026, 1, 4),
        "description": "Wymiana oleju",
        "notes": "Serwis po alarmie",
        "vname": "SLR 2",
    }
]


def test_both_search_endpoints_return_identical_results(authenticated_client):
    cursors: list[MagicMock] = []

    def make_cursor(_conn):
        cursor = MagicMock()
        cursor.fetchall.side_effect = [TRIPS, FUEL, MAINTENANCE]
        cursors.append(cursor)
        return cursor

    with (
        patch("backend.infrastructure.repositories.search.get_db"),
        patch("backend.infrastructure.repositories.search.get_cursor", side_effect=make_cursor),
        patch("backend.routes.main.render_template", return_value="search-page") as render,
    ):
        html_response = authenticated_client.get("/search?q=alarm")
        assert html_response.status_code == 200
        html_results = render.call_args.kwargs["results"]

        api_response = authenticated_client.get("/api/search?q=alarm")
        assert api_response.status_code == 200

    assert api_response.get_json() == html_results
    assert [row["id"] for row in html_results] == [1, 2, 3]
    assert html_results[0]["date"] == "2026-01-02"
    assert html_results[0]["vehicle"] == "GBA 1"
    for cursor in cursors:
        assert len(cursor.execute.call_args_list) == 3
        assert all("LIMIT 20" in call.args[0] for call in cursor.execute.call_args_list)


def test_short_query_returns_no_rows_from_either_endpoint(authenticated_client):
    with (
        patch("backend.infrastructure.repositories.search.get_db") as get_db,
        patch("backend.infrastructure.repositories.search.get_cursor") as get_cursor,
        patch("backend.routes.main.render_template", return_value="search-page") as render,
    ):
        html_response = authenticated_client.get("/search?q=a")
        assert html_response.status_code == 200
        assert render.call_args.kwargs["results"] == []

        api_response = authenticated_client.get("/api/search?q=a")
        assert api_response.status_code == 200
        assert api_response.get_json() == []

    get_db.assert_not_called()
    get_cursor.assert_not_called()


def test_html_search_renders_the_shared_rows(authenticated_client):
    def make_cursor(_conn):
        cursor = MagicMock()
        cursor.fetchall.side_effect = [TRIPS, FUEL, MAINTENANCE]
        return cursor

    with (
        patch("backend.infrastructure.repositories.search.get_db"),
        patch("backend.infrastructure.repositories.search.get_cursor", side_effect=make_cursor),
    ):
        response = authenticated_client.get("/search?q=alarm")

    assert response.status_code == 200
    body = response.get_data(as_text=True)
    assert "GBA 1" in body
    assert "Alarm pożarowy" in body
    assert "Wymiana oleju" in body
