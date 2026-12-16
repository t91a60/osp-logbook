"""CSV import: replay safety (import key), upload limit and 413 handling."""

import io
from typing import cast
from unittest.mock import MagicMock, patch

import psycopg2
import pytest

from backend.application import ImportFuelCommand, ImportFuelOutcome, ImportFuelUseCase
from backend.application.fuel import IMPORT_KEY_WINDOW_DAYS
from backend.domain.exceptions import ValidationError
from backend.infrastructure.repositories.fuel import FuelRepository

ROWS = [{"vehicle_id": "1", "liters": "10", "driver": "Jan", "date": "2026-05-12"}]
KEY = "3f2b9c1e-0a41-4c55-9d0e-aaaaaaaaaaaa"


def _use_case(add_many):
    fuel_repo = MagicMock()
    fuel_repo.add_many.side_effect = add_many
    fuel_repo.find_import_receipt.return_value = None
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
            outcome = use_case.run(
                ImportFuelCommand(rows=ROWS, added_by="jan", import_key=KEY, user_id=7)
            )

        assert outcome == ImportFuelOutcome(1, 0, replayed=False)
        assert log.call_args.kwargs["user_id"] == 7
        assert log.call_args.args[2].startswith(f"[klucz:{KEY}] Import CSV: 1 wpisów, pominięto 0.")

    def test_guard_returns_stored_result_and_skips_insert(self):
        cursor = MagicMock()
        seen = {}

        def add_many(entries, *, audit=None, guard=None):
            assert guard is not None
            seen["skip"] = guard(cursor)
            return 0  # the repository writes nothing when the guard says replay

        use_case, fuel_repo = _use_case(add_many)
        # No receipt before the transaction, but one appears under the lock
        # (a concurrent request committed first).
        fuel_repo.find_import_receipt.return_value = None
        fuel_repo.import_receipt.return_value = (
            f"[klucz:{KEY}] Import CSV: 3 wpisów, pominięto 1. Pojazd ID: 1"
        )
        outcome = use_case.run(
            ImportFuelCommand(rows=ROWS, added_by="jan", import_key=KEY, user_id=7)
        )

        assert seen["skip"] is True
        assert outcome == ImportFuelOutcome(3, 1, replayed=True)
        assert "pg_advisory_xact_lock" in cursor.execute.call_args_list[0].args[0]
        # Serialization is scoped to (account, key), like the receipt itself.
        assert cursor.execute.call_args_list[0].args[1] == (f"fuel-import:7:{KEY}",)
        fuel_repo.import_receipt.assert_called_once_with(
            cursor, f"[klucz:{KEY}] ", 7, IMPORT_KEY_WINDOW_DAYS
        )

    def test_lock_is_scoped_to_account_and_key(self):
        locks = []

        def add_many(entries, *, audit=None, guard=None):
            cursor = MagicMock()
            assert guard is not None
            guard(cursor)
            locks.append(cursor.execute.call_args_list[0].args[1])
            return len(entries)

        use_case, fuel_repo = _use_case(add_many)
        fuel_repo.import_receipt.return_value = None
        for user_id in (7, 8):
            use_case.run(
                ImportFuelCommand(rows=ROWS, added_by="jan", import_key=KEY, user_id=user_id)
            )

        # The same key under two accounts must not contend for one database lock.
        assert locks == [(f"fuel-import:7:{KEY}",), (f"fuel-import:8:{KEY}",)]

    def test_guard_lets_first_attempt_through(self):
        cursor = MagicMock()

        def add_many(entries, *, audit=None, guard=None):
            assert guard is not None
            assert guard(cursor) is False
            return len(entries)

        use_case, fuel_repo = _use_case(add_many)
        fuel_repo.find_import_receipt.return_value = None
        fuel_repo.import_receipt.return_value = None
        outcome = use_case.run(
            ImportFuelCommand(rows=ROWS, added_by="jan", import_key=KEY, user_id=7)
        )

        assert outcome.replayed is False and outcome.imported == 1

    def test_without_key_no_guard_is_used(self):
        captured = {}

        def add_many(entries, *, audit=None, guard=None):
            captured["guard"] = guard
            return len(entries)

        use_case, _ = _use_case(add_many)
        use_case.run(ImportFuelCommand(rows=ROWS, added_by="jan"))

        assert captured["guard"] is None

    def test_committed_receipt_wins_over_current_vehicle_eligibility(self):
        """A retry after the vehicle became ineligible still reports the first outcome."""
        use_case, fuel_repo = _use_case(lambda *a, **k: 0)
        cast(
            MagicMock, use_case._vehicle_repo
        ).get_active.return_value = None  # vehicle deactivated since
        fuel_repo.find_import_receipt.return_value = (
            f"[klucz:{KEY}] Import CSV: 2 wpisów, pominięto 0. Pojazd ID: 1"
        )

        outcome = use_case.run(
            ImportFuelCommand(rows=ROWS, added_by="jan", import_key=KEY, user_id=7)
        )

        assert outcome == ImportFuelOutcome(2, 0, replayed=True)

    def test_confirmed_replay_invalidates_dashboard_caches(self):
        use_case, fuel_repo = _use_case(lambda *a, **k: 0)
        fuel_repo.find_import_receipt.return_value = (
            f"[klucz:{KEY}] Import CSV: 2 wpisów, pominięto 0. Pojazd ID: 1"
        )

        with (
            patch("backend.application.fuel.invalidate_prefix") as prefix,
            patch("backend.application.fuel.invalidate_tags") as tags,
        ):
            outcome = use_case.run(
                ImportFuelCommand(rows=ROWS, added_by="jan", import_key=KEY, user_id=7)
            )

        assert outcome == ImportFuelOutcome(2, 0, replayed=True)
        prefix.assert_called_once_with("dashboard:")
        tags.assert_called_once_with(["dashboard"])
        fuel_repo.add_many.assert_not_called()
        fuel_repo.find_import_receipt.assert_called_once_with(
            f"[klucz:{KEY}] ", 7, IMPORT_KEY_WINDOW_DAYS
        )
        fuel_repo.add_many.assert_not_called()

    def test_keyed_batch_without_valid_rows_and_no_receipt_commits_nothing(self):
        use_case, fuel_repo = _use_case(lambda *a, **k: 0)
        cast(MagicMock, use_case._vehicle_repo).get_active.return_value = None
        fuel_repo.find_import_receipt.return_value = None
        fuel_repo.locked_import_receipt.return_value = None

        outcome = use_case.run(
            ImportFuelCommand(rows=ROWS, added_by="jan", import_key=KEY, user_id=7)
        )

        assert outcome == ImportFuelOutcome(0, 1, replayed=False, final=False)
        fuel_repo.add_many.assert_not_called()
        fuel_repo.locked_import_receipt.assert_called_once_with(
            f"[klucz:{KEY}] ", 7, KEY, IMPORT_KEY_WINDOW_DAYS
        )

    def test_locked_receipt_lookup_takes_the_account_and_key_lock(self):
        conn = MagicMock()
        cur = MagicMock()
        cur.fetchone.return_value = None
        with (
            patch("backend.infrastructure.repositories.fuel.get_db", return_value=conn),
            patch("backend.infrastructure.repositories.fuel.get_cursor") as cursor_cm,
        ):
            cursor_cm.return_value.__enter__.return_value = cur
            result = FuelRepository().locked_import_receipt("[klucz:k] ", 7, KEY, 7)

        assert result is None
        first = cur.execute.call_args_list[0]
        assert "pg_advisory_xact_lock" in first.args[0]
        assert first.args[1] == (f"fuel-import:7:{KEY}",)
        conn.rollback.assert_called_once()

    def test_keyed_zero_row_batch_replays_a_receipt_committed_meanwhile(self):
        use_case, fuel_repo = _use_case(lambda *a, **k: 0)
        cast(MagicMock, use_case._vehicle_repo).get_active.return_value = None
        fuel_repo.find_import_receipt.return_value = None
        # A concurrent request with the same key committed after the first lookup.
        fuel_repo.locked_import_receipt.return_value = (
            f"[klucz:{KEY}] Import CSV: 2 wpisów, pominięto 0. Pojazd ID: 1"
        )

        outcome = use_case.run(
            ImportFuelCommand(rows=ROWS, added_by="jan", import_key=KEY, user_id=7)
        )

        assert outcome == ImportFuelOutcome(2, 0, replayed=True)

    def test_unkeyed_batch_never_looks_up_a_receipt(self):
        use_case, fuel_repo = _use_case(lambda *a, **k: 0)
        cast(MagicMock, use_case._vehicle_repo).get_active.return_value = None

        outcome = use_case.run(ImportFuelCommand(rows=ROWS, added_by="jan"))

        assert outcome == ImportFuelOutcome(0, 1, replayed=False, final=False)
        fuel_repo.find_import_receipt.assert_not_called()

    def test_key_without_an_account_id_is_rejected(self):
        use_case, fuel_repo = _use_case(lambda *a, **k: 0)
        with pytest.raises(ValidationError):
            use_case.run(ImportFuelCommand(rows=ROWS, added_by="jan", import_key=KEY))
        fuel_repo.find_import_receipt.assert_not_called()
        fuel_repo.add_many.assert_not_called()

    @pytest.mark.parametrize("bad", ["short", "has space in key!", "x" * 65, "a%b_cdefgh"])
    def test_invalid_key_is_rejected(self, bad):
        use_case, fuel_repo = _use_case(lambda *a, **k: 0)
        with pytest.raises(ValidationError):
            use_case.run(ImportFuelCommand(rows=ROWS, added_by="jan", import_key=bad, user_id=7))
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
        assert mock_run.call_args.args[0].user_id == 1  # session account, not the name
        assert body["replayed"] is True and body["imported"] == 4
        assert body["outcome"] == "replayed"
        assert "Nic nie dodano ponownie" in body["message"]

    @patch("backend.routes.api.ImportFuelUseCase.execute_outcome")
    def test_invalid_key_is_a_clean_400(self, mock_run, authenticated_client):
        response = self._post(authenticated_client, import_key="bad key!")

        assert response.status_code == 400
        assert response.get_json()["message"] == "Nieprawidłowy klucz importu."
        assert "outcome" not in response.get_json()  # rejected before the import ran
        mock_run.assert_not_called()

    @patch("backend.routes.api.ImportFuelUseCase.execute_outcome")
    def test_database_error_is_an_indeterminate_write_not_a_file_error(
        self, mock_run, authenticated_client
    ):
        mock_run.side_effect = psycopg2.OperationalError("server closed the connection")

        response = self._post(authenticated_client, import_key=KEY)

        body = response.get_json()
        assert response.status_code == 500
        assert body["success"] is False
        assert body["outcome"] == "unknown"
        assert body["code"] == "import_outcome_unknown"
        assert "Nie wiadomo, czy import został zapisany" in body["message"]
        assert "Błąd odczytu pliku" not in body["message"]

    def test_unreadable_file_is_still_a_definite_400(self, authenticated_client):
        response = self._post(authenticated_client, content=b"\xff\xfe\x00bad")

        assert response.status_code == 400
        assert "outcome" not in response.get_json()

    @patch("backend.routes.api.ImportFuelUseCase.execute_outcome")
    def test_validation_error_from_the_use_case_stays_a_definite_400(
        self, mock_run, authenticated_client
    ):
        mock_run.side_effect = ValidationError("Nieprawidłowy klucz importu.")

        response = self._post(authenticated_client, import_key=KEY)

        assert response.status_code == 400
        assert "outcome" not in response.get_json()

    def test_openapi_documents_the_indeterminate_write(self):
        from backend.openapi import build_openapi

        responses = build_openapi()["paths"]["/api/import/csv"]["post"]["responses"]
        assert "import_outcome_unknown" in responses["500"]["description"]

    @patch("backend.routes.api.ImportFuelUseCase.execute_outcome")
    def test_non_final_zero_row_result_is_marked_no_rows(self, mock_run, authenticated_client):
        mock_run.return_value = ImportFuelOutcome(0, 1, replayed=False, final=False)

        response = self._post(authenticated_client, import_key=KEY)

        assert response.status_code == 200
        assert response.get_json()["outcome"] == "no_rows"

    @patch("backend.routes.api.ImportFuelUseCase.execute_outcome")
    def test_no_key_still_imports(self, mock_run, authenticated_client):
        mock_run.return_value = ImportFuelOutcome(1, 0)

        response = self._post(authenticated_client)

        assert response.status_code == 200
        assert mock_run.call_args.args[0].import_key is None
        assert response.get_json()["replayed"] is False
        assert response.get_json()["outcome"] == "imported"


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
            assert csv_upload_limit_bytes() == 2_080_768
            app.config["MAX_CONTENT_LENGTH"] = 1024
            assert csv_upload_limit_bytes() == 1024 - 128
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
        content = b"x" * (38 * 1024)  # under the request cap, over the CSV limit (35 KiB)

        response = authenticated_client.post(
            "/api/import/csv",
            data={"_csrf_token": csrf, "file": (io.BytesIO(content), "d.csv")},
            content_type="multipart/form-data",
        )

        assert response.status_code == 400
        assert response.get_json()["message"] == "Plik CSV jest zbyt duży (limit 35 KB)."

    @patch("backend.routes.api.ImportFuelUseCase.execute_outcome")
    def test_small_multipart_upload_under_a_1_kib_cap_succeeds(
        self, mock_run, app, authenticated_client
    ):
        mock_run.return_value = ImportFuelOutcome(1, 0)
        app.config["MAX_CONTENT_LENGTH"] = 1024
        with authenticated_client.session_transaction() as sess:
            csrf = sess["_csrf_token"]

        response = authenticated_client.post(
            "/api/import/csv",
            data={
                "_csrf_token": csrf,
                "file": (io.BytesIO(b"vehicle_id,liters\n1,10\n"), "d.csv"),
            },
            content_type="multipart/form-data",
        )

        assert response.status_code == 200, response.get_data(as_text=True)
        assert response.get_json()["success"] is True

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

    def test_nginx_example_returns_the_same_json_413_for_the_api(self, app, authenticated_client):
        """nginx rejects oversized bodies before Flask; its JSON must match Flask's."""
        import json
        import pathlib
        import re

        repo_root = pathlib.Path(__file__).resolve().parents[1]
        conf = (repo_root / "etc/nginx/sites-available/osp-logbook.conf").read_text(
            encoding="utf-8"
        )
        api_block = re.search(r"location /api/ \{(.*?)\n    \}", conf, re.S)
        assert api_block and "error_page 413 = @json413;" in api_block.group(1)
        named = re.search(r"location @json413 \{(.*?)\n    \}", conf, re.S)
        assert named and "default_type application/json;" in named.group(1)
        returned = re.search(r"return 413 '(.*)';", named.group(1))
        assert returned
        nginx_body = json.loads(returned.group(1))

        app.config["MAX_CONTENT_LENGTH"] = 2 * 1024 * 1024
        with authenticated_client.session_transaction() as sess:
            csrf = sess["_csrf_token"]
        flask_body = authenticated_client.post(
            "/api/import/csv",
            data={
                "_csrf_token": csrf,
                "file": (io.BytesIO(b"x" * (2 * 1024 * 1024 + 10)), "d.csv"),
            },
            content_type="multipart/form-data",
        ).get_json()

        assert nginx_body == flask_body
        assert "client_max_body_size 2M;" in conf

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
    def test_page_loads_external_script_with_replay_window(self, _v, authenticated_client):
        html = authenticated_client.get("/import").get_data(as_text=True)

        assert "/static/js/osp-import.js" in html
        assert "<script nonce" not in html.split('id="importForm"')[1].split("</main>")[0]
        assert f'data-replay-days="{IMPORT_KEY_WINDOW_DAYS}"' in html
        assert 'data-endpoint="/api/import/csv"' in html

    def test_unknown_outcome_does_not_promise_a_blind_retry(self, authenticated_client):
        script = authenticated_client.get("/static/js/osp-import.js").get_data(as_text=True)

        assert "Nie wiadomo, czy import się udał" in script
        assert "Sprawdź listę tankowań albo logi systemowe" in script
        assert "tylko w ciągu" in script and "replayDays" in script
        assert "spróbuj ponownie" not in script.lower()
        assert 'formData.append("import_key"' in script


class TestImportPageAccount:
    @patch("backend.routes.main.get_vehicles_cached", return_value=[])
    def test_page_exposes_the_account_id_for_the_pending_registry(self, _v, authenticated_client):
        html = authenticated_client.get("/import").get_data(as_text=True)
        assert 'data-account-id="1"' in html
