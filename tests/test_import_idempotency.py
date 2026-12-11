"""CSV import: replay safety (import key), upload limit and 413 handling."""

import io
from unittest.mock import MagicMock, patch

import pytest

from backend.application import ImportFuelCommand, ImportFuelOutcome, ImportFuelUseCase
from backend.domain.exceptions import ValidationError

ROWS = [{"vehicle_id": "1", "liters": "10", "driver": "Jan", "date": "2026-05-12"}]
KEY = "3f2b9c1e-0a41-4c55-9d0e-aaaaaaaaaaaa"


def _use_case(add_many):
    fuel_repo = MagicMock()
    fuel_repo.add_many.side_effect = add_many
    vehicle_repo = MagicMock()
    vehicle_repo.get_active.return_value = {"id": 1}
    return ImportFuelUseCase(fuel_repo=fuel_repo, vehicle_repo=vehicle_repo), fuel_repo


class TestImportKeyUseCase:
    def test_audit_entry_carries_the_key(self):
        def add_many(entries, *, audit=None, guard=None):
            assert audit is not None
            audit(MagicMock())
            return len(entries)

        use_case, _ = _use_case(add_many)
        with patch("backend.application.fuel.AuditService.log") as log:
            outcome = use_case.run(ImportFuelCommand(rows=ROWS, added_by="jan", import_key=KEY))

        assert outcome == ImportFuelOutcome(1, 0, replayed=False)
        assert log.call_args.args[2].startswith(f"[klucz:{KEY}] Import CSV: 1 wpisów, pominięto 0.")

    def test_guard_returns_stored_result_and_skips_insert(self):
        cursor = MagicMock()
        cursor.fetchone.return_value = {
            "details": f"[klucz:{KEY}] Import CSV: 3 wpisów, pominięto 1. Pojazd ID: 1"
        }
        seen = {}

        def add_many(entries, *, audit=None, guard=None):
            assert guard is not None
            seen["skip"] = guard(cursor)
            return 0  # the repository writes nothing when the guard says replay

        use_case, _ = _use_case(add_many)
        outcome = use_case.run(ImportFuelCommand(rows=ROWS, added_by="jan", import_key=KEY))

        assert seen["skip"] is True
        assert outcome == ImportFuelOutcome(3, 1, replayed=True)
        sql = [c.args[0] for c in cursor.execute.call_args_list]
        assert "pg_advisory_xact_lock" in sql[0]
        assert "details LIKE" in sql[1]
        params = cursor.execute.call_args_list[1].args[1]
        assert params == ("jan", f"[klucz:{KEY}] %")

    def test_guard_lets_first_attempt_through(self):
        cursor = MagicMock()
        cursor.fetchone.return_value = None

        def add_many(entries, *, audit=None, guard=None):
            assert guard is not None
            assert guard(cursor) is False
            return len(entries)

        use_case, _ = _use_case(add_many)
        outcome = use_case.run(ImportFuelCommand(rows=ROWS, added_by="jan", import_key=KEY))

        assert outcome.replayed is False and outcome.imported == 1

    def test_without_key_no_guard_is_used(self):
        captured = {}

        def add_many(entries, *, audit=None, guard=None):
            captured["guard"] = guard
            return len(entries)

        use_case, _ = _use_case(add_many)
        use_case.run(ImportFuelCommand(rows=ROWS, added_by="jan"))

        assert captured["guard"] is None

    @pytest.mark.parametrize("bad", ["short", "has space in key!", "x" * 65, "a%b_cdefgh"])
    def test_invalid_key_is_rejected(self, bad):
        use_case, fuel_repo = _use_case(lambda *a, **k: 0)
        with pytest.raises(ValidationError):
            use_case.run(ImportFuelCommand(rows=ROWS, added_by="jan", import_key=bad))
        fuel_repo.add_many.assert_not_called()


class TestImportApi:
    def _post(self, client, content=b"vehicle_id,liters\n1,10\n", **fields):
        with client.session_transaction() as sess:
            csrf = sess["_csrf_token"]
        data = {"_csrf_token": csrf, "file": (io.BytesIO(content), "d.csv"), **fields}
        return client.post("/api/import/csv", data=data, content_type="multipart/form-data")

    @patch("backend.routes.api.ImportFuelUseCase.execute_outcome")
    def test_key_is_forwarded_and_replay_is_reported(self, mock_run, authenticated_client):
        mock_run.return_value = ImportFuelOutcome(4, 1, replayed=True)

        response = self._post(authenticated_client, import_key=KEY)

        body = response.get_json()
        assert response.status_code == 200
        assert mock_run.call_args.args[0].import_key == KEY
        assert body["replayed"] is True and body["imported"] == 4
        assert "Nic nie dodano ponownie" in body["message"]

    @patch("backend.routes.api.ImportFuelUseCase.execute_outcome")
    def test_invalid_key_is_a_clean_400(self, mock_run, authenticated_client):
        response = self._post(authenticated_client, import_key="bad key!")

        assert response.status_code == 400
        assert response.get_json()["message"] == "Nieprawidłowy klucz importu."
        mock_run.assert_not_called()

    @patch("backend.routes.api.ImportFuelUseCase.execute_outcome")
    def test_no_key_still_imports(self, mock_run, authenticated_client):
        mock_run.return_value = ImportFuelOutcome(1, 0)

        response = self._post(authenticated_client)

        assert response.status_code == 200
        assert mock_run.call_args.args[0].import_key is None
        assert response.get_json()["replayed"] is False


class TestUploadLimit:
    def test_limit_follows_config_minus_multipart_overhead(self, app):
        from backend.routes.api import (
            MAX_CSV_BYTES,
            MULTIPART_OVERHEAD_BYTES,
            csv_upload_limit_bytes,
        )

        with app.app_context():
            app.config["MAX_CONTENT_LENGTH"] = 2 * 1024 * 1024
            assert csv_upload_limit_bytes() == 2 * 1024 * 1024 - MULTIPART_OVERHEAD_BYTES
            app.config["MAX_CONTENT_LENGTH"] = 100 * 1024 * 1024
            assert csv_upload_limit_bytes() == MAX_CSV_BYTES
            app.config["MAX_CONTENT_LENGTH"] = None
            assert csv_upload_limit_bytes() == MAX_CSV_BYTES

    @patch("backend.routes.main.get_vehicles_cached", return_value=[])
    def test_page_shows_the_real_limit(self, _vehicles, app, authenticated_client):
        app.config["MAX_CONTENT_LENGTH"] = 2 * 1024 * 1024

        html = authenticated_client.get("/import").get_data(as_text=True)

        assert 'data-limit-bytes="2080768"' in html
        assert "maks. 1,9 MB" in html
        assert "5 MB" not in html and "5 * 1024" not in html

    def test_api_message_names_the_effective_limit(self, app, authenticated_client):
        app.config["MAX_CONTENT_LENGTH"] = 40 * 1024
        with authenticated_client.session_transaction() as sess:
            csrf = sess["_csrf_token"]
        content = b"x" * (30 * 1024)  # under the request cap, over the CSV limit (24 KiB)

        response = authenticated_client.post(
            "/api/import/csv",
            data={"_csrf_token": csrf, "file": (io.BytesIO(content), "d.csv")},
            content_type="multipart/form-data",
        )

        assert response.status_code == 400
        assert response.get_json()["message"] == "Plik CSV jest zbyt duży (limit 24 KB)."

    def test_request_over_content_length_returns_json_413(self, app, authenticated_client):
        app.config["MAX_CONTENT_LENGTH"] = 2 * 1024 * 1024
        with authenticated_client.session_transaction() as sess:
            csrf = sess["_csrf_token"]
        content = b"x" * (2 * 1024 * 1024 + 10)

        response = authenticated_client.post(
            "/api/import/csv",
            data={"_csrf_token": csrf, "file": (io.BytesIO(content), "d.csv")},
            content_type="multipart/form-data",
        )

        assert response.status_code == 413
        assert response.mimetype == "application/json"
        body = response.get_json()
        assert body["success"] is False and body["code"] == "payload_too_large"
        assert "za duże" in body["message"] and "2 MB" in body["message"]

    def test_413_outside_api_is_a_polish_page(self, app, authenticated_client):
        app.config["MAX_CONTENT_LENGTH"] = 1024
        with authenticated_client.session_transaction() as sess:
            csrf = sess["_csrf_token"]

        response = authenticated_client.post(
            "/logout", data={"_csrf_token": csrf, "pad": "x" * 4096}
        )

        assert response.status_code == 413
        assert "Plik jest za duży" in response.get_data(as_text=True)


class TestImportPageScript:
    @patch("backend.routes.main.get_vehicles_cached", return_value=[])
    def test_unknown_outcome_does_not_promise_a_blind_retry(self, _v, authenticated_client):
        html = authenticated_client.get("/import").get_data(as_text=True)

        assert "Nie wiadomo, czy import się udał" in html
        assert "Sprawdź listę tankowań albo logi systemowe" in html
        assert "nie doda wpisów drugi raz" in html
        assert "spróbuj ponownie" not in html.lower()
        assert 'formData.append("import_key"' in html
