"""Extended tests for backend/routes/api.py edge cases."""

import io
from unittest.mock import MagicMock, patch


class TestApiTripExtended:
    def test_add_trip_invalid_odo_start_returns_400(self, authenticated_client):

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
                "odo_start": "abc",
            },
        )

        assert response.status_code == 400

    @patch("backend.routes.api.StartTripUseCase.execute")
    def test_add_trip_custom_purpose_uses_custom_value(self, mock_execute, authenticated_client):

        with authenticated_client.session_transaction() as sess:
            csrf = sess["_csrf_token"]

        response = authenticated_client.post(
            "/api/trips",
            data={
                "_csrf_token": csrf,
                "vehicle_id": "1",
                "date": "2024-01-01",
                "driver": "Jan",
                "purpose_select": "__inne__",
                "purpose_custom": "Alarm pożarowy",
            },
        )

        assert response.status_code == 200
        mock_execute.assert_called_once()

    def test_add_trip_requires_login(self, client):
        assert client.post("/api/trips", data={"vehicle_id": "1"}).status_code == 401


class TestApiFuelExtended:
    def test_add_fuel_non_numeric_liters_returns_400(self, authenticated_client):

        with authenticated_client.session_transaction() as sess:
            csrf = sess["_csrf_token"]

        response = authenticated_client.post(
            "/api/fuel",
            data={
                "_csrf_token": csrf,
                "vehicle_id": "1",
                "date": "2024-01-01",
                "driver": "Jan",
                "liters": "abc",
            },
        )

        assert response.status_code == 400

    @patch("backend.routes.api.AddFuelUseCase.execute")
    def test_add_fuel_optional_fields_empty(self, mock_execute, authenticated_client):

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
                "cost": "",
                "odometer": "",
                "notes": "",
            },
        )

        assert response.status_code == 200
        mock_execute.assert_called_once()

    def test_add_fuel_requires_login(self, client):
        assert client.post("/api/fuel", data={"vehicle_id": "1"}).status_code == 401


class TestApiMaintenanceExtended:
    @patch("backend.routes.api.AddMaintenanceUseCase.execute")
    def test_add_maintenance_invalid_status_defaults_to_pending(
        self,
        mock_execute,
        authenticated_client,
    ):

        with authenticated_client.session_transaction() as sess:
            csrf = sess["_csrf_token"]

        response = authenticated_client.post(
            "/api/maintenance",
            data={
                "_csrf_token": csrf,
                "vehicle_id": "1",
                "date": "2024-01-01",
                "description": "Test maintenance",
                "priority": "high",
                "status": "invalid_status",
            },
        )

        assert response.status_code == 200
        mock_execute.assert_called_once()

    @patch("backend.routes.api.AddMaintenanceUseCase.execute")
    def test_add_maintenance_due_date(self, mock_execute, authenticated_client):

        with authenticated_client.session_transaction() as sess:
            csrf = sess["_csrf_token"]

        response = authenticated_client.post(
            "/api/maintenance",
            data={
                "_csrf_token": csrf,
                "vehicle_id": "1",
                "date": "2024-01-01",
                "description": "Scheduled service",
                "priority": "low",
                "due_date": "2024-04-01",
            },
        )

        assert response.status_code == 200
        mock_execute.assert_called_once()

    def test_add_maintenance_requires_login(self, client):
        assert client.post("/api/maintenance", data={"vehicle_id": "1"}).status_code == 401


class TestQuickStatus:
    @patch("backend.routes.api.UseCaseFactory")
    def test_aggregates_cards_once_and_maps_overdue_counts(
        self, mock_factory, authenticated_client
    ):
        vehicle_repo = MagicMock()
        vehicle_repo.get_all.return_value = [{"id": 1, "name": "Ducato", "plate": "SBI 001"}]
        dashboard_repo = MagicMock()
        dashboard_repo.get_vehicle_cards.return_value = [
            {
                "id": 1,
                "last_trip_date": "2026-01-01",
                "last_fuel_date": "2026-01-02",
                "last_km": 100,
            }
        ]
        maintenance_repo = MagicMock()
        maintenance_repo.get_overdue_counts.return_value = {1: 2}
        mock_factory.get_vehicle_repo.return_value = vehicle_repo
        mock_factory.get_dashboard_repo.return_value = dashboard_repo
        mock_factory.get_maintenance_repo.return_value = maintenance_repo

        response = authenticated_client.get("/api/quick-status")

        assert response.status_code == 200
        assert response.get_json() == [
            {
                "id": 1,
                "name": "Ducato",
                "plate": "SBI 001",
                "last_trip": "2026-01-01",
                "last_fuel": "2026-01-02",
                "last_km": 100,
                "overdue_count": 2,
            }
        ]
        dashboard_repo.get_vehicle_cards.assert_called_once()
        maintenance_repo.get_overdue_counts.assert_called_once()
        maintenance_repo.get_page.assert_not_called()


class TestCsvImportLimits:
    def _post_csv(self, client, content: bytes, filename: str = "data.csv"):
        with client.session_transaction() as sess:
            csrf = sess["_csrf_token"]
        return client.post(
            "/api/import/csv",
            data={"_csrf_token": csrf, "file": (io.BytesIO(content), filename)},
            content_type="multipart/form-data",
        )

    def test_rejects_too_large_file(self, authenticated_client, monkeypatch):
        monkeypatch.setattr("backend.routes.api.MAX_CSV_BYTES", 10)

        response = self._post_csv(authenticated_client, b"x" * 11)

        assert response.status_code == 400
        assert "zbyt duży" in response.get_json()["message"]

    def test_invalid_utf8_returns_generic_error(self, authenticated_client):
        response = self._post_csv(authenticated_client, b"\xff\xfe\x00")

        assert response.status_code == 400
        assert "UTF-8" in response.get_json()["message"]

    @patch("backend.routes.api.ImportFuelUseCase.execute_outcome")
    def test_row_limit_truncates_import(self, mock_execute, authenticated_client, monkeypatch):
        from backend.application import ImportFuelOutcome

        monkeypatch.setattr("backend.routes.api.MAX_CSV_ROWS", 2)
        mock_execute.return_value = ImportFuelOutcome(2, 0)
        content = b"vehicle_id,liters\n1,10\n2,20\n3,30\n"

        response = self._post_csv(authenticated_client, content)

        assert response.status_code == 200
        body = response.get_json()
        assert body["imported"] == 2
        assert "Przetworzono tylko pierwsze 2" in body["message"]
        assert len(mock_execute.call_args.args[0].rows) == 2
