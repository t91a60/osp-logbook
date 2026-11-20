"""Tests for backend/routes/api.py — repository-backed JSON endpoints."""

from unittest.mock import patch


class TestValidationHelpers:
    def test_json_error_helper(self, app_context):
        from backend.routes.api import _json_error

        response, status = _json_error("bad", 400)
        assert status == 400
        assert response.get_json()["success"] is False

    def test_openapi_document_is_served(self, client):
        response = client.get("/api/openapi.json")
        assert response.status_code == 200
        payload = response.get_json()
        assert payload["openapi"].startswith("3.")
        assert payload["info"]["license"]["name"] == "MIT"
        assert "/api/trips" in payload["paths"]
        assert "/health" in payload["paths"]

    def test_parse_trip_equipment_form_valid(self):
        from backend.helpers import parse_trip_equipment_form

        class DummyForm:
            def getlist(self, key):
                values = {
                    "eq_id[]": ["1"],
                    "eq_qty[]": ["2"],
                    "eq_min[]": ["30"],
                }
                return values.get(key, [])

        assert parse_trip_equipment_form(DummyForm()) == [
            {"equipment_id": 1, "quantity_used": 2, "minutes_used": 30},
        ]


class TestApiTripEndpoint:
    @patch("backend.routes.api.AddTripUseCase.execute")
    def test_completed_trip_form_uses_completed_use_case(
        self,
        mock_execute,
        authenticated_client,
    ):
        mock_execute.return_value = 43
        with authenticated_client.session_transaction() as sess:
            csrf = sess["_csrf_token"]

        response = authenticated_client.post(
            "/api/trips",
            data={
                "_csrf_token": csrf,
                "vehicle_id": "1",
                "date": "2024-01-01",
                "time_start": "08:00",
                "time_end": "09:15",
                "driver": "Jan Kowalski",
                "odo_start": "1000",
                "odo_end": "1010",
                "purpose_select": "Ćwiczenia",
            },
        )

        assert response.status_code == 200
        assert response.get_json()["trip_id"] == 43
        mock_execute.assert_called_once()

    @patch("backend.routes.api.FinishTripUseCase.execute")
    def test_finish_trip_success(self, mock_execute, authenticated_client):
        mock_execute.return_value = 42
        with authenticated_client.session_transaction() as sess:
            csrf = sess["_csrf_token"]

        response = authenticated_client.post(
            "/api/trips/42/finish",
            data={
                "_csrf_token": csrf,
                "odo_end": "1010",
                "time_end": "09:15",
            },
        )

        assert response.status_code == 200
        assert response.get_json()["success"] is True
        mock_execute.assert_called_once()

    @patch("backend.routes.api.StartTripUseCase.execute")
    def test_add_trip_missing_vehicle_returns_400(self, mock_execute, authenticated_client):
        from backend.domain.exceptions import ValidationError

        mock_execute.side_effect = ValidationError("Nieprawidłowy pojazd.")

        with authenticated_client.session_transaction() as sess:
            csrf = sess["_csrf_token"]

        response = authenticated_client.post(
            "/api/trips",
            data={
                "_csrf_token": csrf,
                "vehicle_id": "999",
                "date": "2024-01-01",
                "driver": "Jan",
                "purpose": "Test",
            },
        )

        assert response.status_code == 400
        assert response.get_json()["success"] is False

    @patch("backend.routes.api.AddTripUseCase.execute")
    def test_add_trip_success(self, mock_execute, authenticated_client):
        mock_execute.return_value = 43

        with authenticated_client.session_transaction() as sess:
            csrf = sess["_csrf_token"]

        response = authenticated_client.post(
            "/api/trips",
            data={
                "_csrf_token": csrf,
                "vehicle_id": "1",
                "date": "2024-01-01",
                "driver": "Jan Kowalski",
                "purpose_select": "Ćwiczenia",
                "odo_start": "1000",
                "odo_end": "1050",
            },
        )

        assert response.status_code == 200
        assert response.get_json()["success"] is True
        mock_execute.assert_called_once()

    def test_add_trip_with_equipment_missing_minutes_returns_400(self, authenticated_client):

        with authenticated_client.session_transaction() as sess:
            csrf = sess["_csrf_token"]

        response = authenticated_client.post(
            "/api/trips",
            data={
                "_csrf_token": csrf,
                "vehicle_id": "1",
                "date": "2024-01-01",
                "driver": "Jan",
                "purpose": "Test",
                "eq_id[]": ["10"],
                "eq_min[]": [""],
            },
        )

        assert response.status_code == 400


class TestApiFuelEndpoint:
    @patch("backend.routes.api.AddFuelUseCase.execute")
    def test_add_fuel_missing_vehicle_returns_400(self, mock_execute, authenticated_client):
        from backend.domain.exceptions import ValidationError

        mock_execute.side_effect = ValidationError("Nieprawidłowy pojazd.")

        with authenticated_client.session_transaction() as sess:
            csrf = sess["_csrf_token"]

        response = authenticated_client.post(
            "/api/fuel",
            data={
                "_csrf_token": csrf,
                "vehicle_id": "999",
                "date": "2024-01-01",
                "driver": "Jan",
                "liters": "50",
            },
        )

        assert response.status_code == 400

    @patch("backend.routes.api.AddFuelUseCase.execute")
    def test_add_fuel_success(self, mock_execute, authenticated_client):

        with authenticated_client.session_transaction() as sess:
            csrf = sess["_csrf_token"]

        response = authenticated_client.post(
            "/api/fuel",
            data={
                "_csrf_token": csrf,
                "vehicle_id": "1",
                "date": "2024-01-01",
                "driver": "Jan",
                "liters": "30",
                "cost": "100",
                "odometer": "15000",
            },
        )

        assert response.status_code == 200
        assert response.get_json()["success"] is True
        mock_execute.assert_called_once()


class TestApiMaintenanceEndpoint:
    @patch("backend.routes.api.AddMaintenanceUseCase.execute")
    def test_add_maintenance_missing_vehicle_returns_400(self, mock_execute, authenticated_client):
        from backend.domain.exceptions import ValidationError

        mock_execute.side_effect = ValidationError("Nieprawidłowy pojazd.")

        with authenticated_client.session_transaction() as sess:
            csrf = sess["_csrf_token"]

        response = authenticated_client.post(
            "/api/maintenance",
            data={
                "_csrf_token": csrf,
                "vehicle_id": "999",
                "date": "2024-01-01",
                "description": "Test",
            },
        )

        assert response.status_code == 400

    @patch("backend.routes.api.AddMaintenanceUseCase.execute")
    def test_add_maintenance_success(self, mock_execute, authenticated_client):

        with authenticated_client.session_transaction() as sess:
            csrf = sess["_csrf_token"]

        response = authenticated_client.post(
            "/api/maintenance",
            data={
                "_csrf_token": csrf,
                "vehicle_id": "1",
                "date": "2024-01-01",
                "description": "Wymiana oleju",
                "priority": "high",
                "status": "pending",
            },
        )

        assert response.status_code == 200
        assert response.get_json()["success"] is True
        mock_execute.assert_called_once()


class TestApiSupportEndpoints:
    @patch("backend.routes.api.get_or_set")
    def test_last_km_returns_json(self, mock_get_or_set, authenticated_client):
        mock_get_or_set.return_value = (12345, "2024-05-01")

        response = authenticated_client.get("/api/vehicle/1/last_km")

        assert response.status_code == 200
        data = response.get_json()
        assert data["km"] == 12345
        assert data["date"] == "2024-05-01"
        assert isinstance(data["days_ago"], int)

    @patch("backend.routes.api.get_or_set")
    def test_drivers_returns_list(self, mock_get_or_set, authenticated_client):
        mock_get_or_set.return_value = ["Jan", "Anna"]

        response = authenticated_client.get("/api/drivers")

        assert response.status_code == 200
        assert response.get_json() == ["Jan", "Anna"]

    def test_support_endpoints_require_login(self, client):
        assert client.get("/api/drivers").status_code == 302
        assert client.get("/api/vehicle/1/last_km").status_code == 302
