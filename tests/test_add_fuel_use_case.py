"""
Unit tests for AddFuelUseCase, EditFuelUseCase, DeleteFuelUseCase
in backend/application/fuel.py.

All tests use injected mock repositories — no Flask test client, no DB.
"""

from datetime import date
from typing import Any
from unittest.mock import MagicMock, patch

import pytest

from backend.application.fuel import (
    AddFuelCommand,
    AddFuelUseCase,
    DeleteFuelCommand,
    DeleteFuelUseCase,
    EditFuelCommand,
    EditFuelUseCase,
    ImportFuelCommand,
    ImportFuelUseCase,
)
from backend.domain.exceptions import ForbiddenError, NotFoundError, ValidationError


def _valid_add_cmd(**overrides: Any):
    defaults: dict[str, Any] = dict(
        vehicle_id="1",
        date_val="2026-05-12",
        driver="Jan Kowalski",
        odometer="37500",
        liters="40.5",
        cost="220.00",
        notes="",
        added_by="jan",
    )
    defaults.update(overrides)
    return AddFuelCommand(**defaults)


def _insert_with_audit(entries, *, audit=None, guard=None):
    """Stand-in for FuelRepository.add_many, which runs the callback in-txn."""
    if audit is not None:
        audit(MagicMock())
    return len(entries)


def _valid_edit_cmd(**overrides: Any):
    defaults: dict[str, Any] = dict(
        entry_id=1,
        vehicle_id="1",
        date_val="2026-05-12",
        driver="Jan Kowalski",
        odometer="37500",
        liters="40.5",
        cost="220.00",
        notes="",
        requester="jan",
        is_admin=False,
    )
    defaults.update(overrides)
    return EditFuelCommand(**defaults)


class TestImportFuelUseCase:
    def _use_case(self):
        fuel_repo = MagicMock()
        # The real repository runs the audit callback inside its transaction.
        fuel_repo.add_many.side_effect = _insert_with_audit
        vehicle_repo = MagicMock()
        vehicle_repo.get_active.return_value = {"id": 1}
        return (
            ImportFuelUseCase(fuel_repo=fuel_repo, vehicle_repo=vehicle_repo),
            fuel_repo,
            vehicle_repo,
        )

    def test_batch_inserts_once_and_reuses_vehicle_lookup(self):
        use_case, fuel_repo, vehicle_repo = self._use_case()
        fuel_repo.add_many.return_value = 2
        rows = [
            {"vehicle_id": "1", "liters": "10", "driver": "Jan", "date": "2026-05-12"},
            {"vehicle_id": "1", "liters": "20", "driver": "Jan", "date": "2026-05-12"},
        ]

        with patch("backend.application.fuel.AuditService.log") as mock_audit:
            imported, errors = use_case.execute_instance(
                ImportFuelCommand(rows=rows, added_by="jan")
            )

        assert (imported, errors) == (2, 0)
        fuel_repo.add_many.assert_called_once()
        assert len(fuel_repo.add_many.call_args.args[0]) == 2
        vehicle_repo.get_active.assert_called_once_with(1)
        mock_audit.assert_called_once()

    def test_audit_entry_records_vehicle_date_and_liters_per_row(self):
        use_case, fuel_repo, vehicle_repo = self._use_case()
        fuel_repo.add_many.return_value = 2
        vehicle_repo.get_active.side_effect = [{"id": 1}, {"id": 2}]
        rows = [
            {"vehicle_id": "1", "liters": "10", "driver": "Jan", "date": "2026-05-12"},
            {"vehicle_id": "2", "liters": "30.5", "driver": "Jan", "date": "2026-05-13"},
        ]

        with patch("backend.application.fuel.AuditService.log") as mock_audit:
            use_case.execute_instance(ImportFuelCommand(rows=rows, added_by="jan"))

        details = mock_audit.call_args.args[2]
        assert "2 wpisów, pominięto 0" in details
        assert "Pojazd ID: 1, Litry: 10.0, Data: 2026-05-12" in details
        assert "Pojazd ID: 2, Litry: 30.5, Data: 2026-05-13" in details

    def test_invalid_rows_are_skipped(self):
        use_case, fuel_repo, _ = self._use_case()
        fuel_repo.add_many.return_value = 1
        rows = [
            {"vehicle_id": "0", "liters": "10", "driver": "Jan", "date": "2026-05-12"},
            {"vehicle_id": "1", "liters": "abc", "driver": "Jan", "date": "2026-05-12"},
            {"vehicle_id": "1", "liters": "10", "driver": "Jan", "date": "2026-05-12"},
        ]

        with patch("backend.application.fuel.AuditService.log"):
            imported, errors = use_case.execute_instance(
                ImportFuelCommand(rows=rows, added_by="jan")
            )

        assert (imported, errors) == (1, 2)
        assert len(fuel_repo.add_many.call_args.args[0]) == 1

    def test_nothing_valid_skips_insert(self):
        use_case, fuel_repo, _ = self._use_case()
        rows = [{"vehicle_id": "1", "liters": "0", "driver": "Jan", "date": "2026-05-12"}]

        imported, errors = use_case.execute_instance(ImportFuelCommand(rows=rows, added_by="jan"))

        assert (imported, errors) == (0, 1)
        fuel_repo.add_many.assert_not_called()

    def test_negative_cost_is_skipped_before_batch(self):
        use_case, fuel_repo, _ = self._use_case()
        fuel_repo.add_many.return_value = 1
        rows = [
            {
                "vehicle_id": "1",
                "liters": "10",
                "cost": "-5",
                "driver": "Jan",
                "date": "2026-05-12",
            },
            {"vehicle_id": "1", "liters": "10", "cost": "5", "driver": "Jan", "date": "2026-05-12"},
        ]

        with patch("backend.application.fuel.AuditService.log"):
            imported, errors = use_case.execute_instance(
                ImportFuelCommand(rows=rows, added_by="jan")
            )

        assert (imported, errors) == (1, 1)
        prepared = fuel_repo.add_many.call_args.args[0]
        assert len(prepared) == 1
        assert prepared[0]["cost"] == 5.0

    def test_blank_date_falls_back_to_today(self):
        use_case, fuel_repo, _ = self._use_case()
        fuel_repo.add_many.return_value = 1
        rows = [{"vehicle_id": "1", "liters": "10", "driver": "Jan", "date": "   "}]

        with patch("backend.application.fuel.AuditService.log"):
            imported, _ = use_case.execute_instance(ImportFuelCommand(rows=rows, added_by="jan"))

        assert imported == 1
        assert fuel_repo.add_many.call_args.args[0][0]["date_val"] == date.today().isoformat()

    def test_invalid_nonempty_date_is_skipped(self):
        use_case, fuel_repo, _ = self._use_case()
        rows = [{"vehicle_id": "1", "liters": "10", "driver": "Jan", "date": "2026-13-01"}]

        imported, errors = use_case.execute_instance(ImportFuelCommand(rows=rows, added_by="jan"))

        assert (imported, errors) == (0, 1)
        fuel_repo.add_many.assert_not_called()

    def test_audit_failure_aborts_the_batch_instead_of_leaving_it_unlogged(self):
        use_case, fuel_repo, _ = self._use_case()
        rows = [{"vehicle_id": "1", "liters": "10", "driver": "Jan", "date": "2026-05-12"}]

        with (
            patch(
                "backend.application.fuel.AuditService.log",
                side_effect=RuntimeError("audit down"),
            ),
            pytest.raises(RuntimeError, match="audit down"),
        ):
            use_case.execute_instance(ImportFuelCommand(rows=rows, added_by="jan"))

        fuel_repo.add_many.assert_called_once()

    def test_missing_notes_cell_becomes_empty_string(self):
        use_case, fuel_repo, _ = self._use_case()
        fuel_repo.add_many.return_value = 1
        # csv.DictReader yields None for omitted trailing cells.
        rows = [
            {
                "vehicle_id": "1",
                "liters": "10",
                "driver": "Jan",
                "date": "2026-05-12",
                "notes": None,
            }
        ]

        with patch("backend.application.fuel.AuditService.log"):
            use_case.execute_instance(ImportFuelCommand(rows=rows, added_by="jan"))

        assert fuel_repo.add_many.call_args.args[0][0]["notes"] == ""


class TestAddFuelUseCase:
    def test_valid_fuel_entry_succeeds(self, mock_fuel_repo, mock_vehicle_repo):
        uc = AddFuelUseCase(fuel_repo=mock_fuel_repo, vehicle_repo=mock_vehicle_repo)
        with patch("backend.application.fuel.AuditService"):
            uc.execute_instance(_valid_add_cmd())
        mock_fuel_repo.add.assert_called_once()

    def test_missing_driver_raises_validation_error(self, mock_fuel_repo, mock_vehicle_repo):
        uc = AddFuelUseCase(fuel_repo=mock_fuel_repo, vehicle_repo=mock_vehicle_repo)
        with pytest.raises(ValidationError):
            uc.execute_instance(_valid_add_cmd(driver=""))

    def test_invalid_date_raises_validation_error(self, mock_fuel_repo, mock_vehicle_repo):
        uc = AddFuelUseCase(fuel_repo=mock_fuel_repo, vehicle_repo=mock_vehicle_repo)
        with pytest.raises(ValidationError):
            uc.execute_instance(_valid_add_cmd(date_val="not-a-date"))

    def test_missing_liters_raises_validation_error(self, mock_fuel_repo, mock_vehicle_repo):
        uc = AddFuelUseCase(fuel_repo=mock_fuel_repo, vehicle_repo=mock_vehicle_repo)
        with pytest.raises(ValidationError):
            uc.execute_instance(_valid_add_cmd(liters=None))

    def test_non_numeric_liters_raises_validation_error(self, mock_fuel_repo, mock_vehicle_repo):
        uc = AddFuelUseCase(fuel_repo=mock_fuel_repo, vehicle_repo=mock_vehicle_repo)
        with pytest.raises(ValidationError):
            uc.execute_instance(_valid_add_cmd(liters="abc"))

    def test_negative_liters_accepted_by_use_case(self, mock_fuel_repo, mock_vehicle_repo):
        """AddFuelUseCase uses _to_float_field which only rejects non-numeric strings, not
        negative values. Positive-value enforcement is handled at the route/form layer, not
        in the use case itself. This test documents the current (permissive) behavior."""
        uc = AddFuelUseCase(fuel_repo=mock_fuel_repo, vehicle_repo=mock_vehicle_repo)
        with patch("backend.application.fuel.AuditService"):
            uc.execute_instance(_valid_add_cmd(liters="-5"))
        mock_fuel_repo.add.assert_called_once()

    def test_zero_liters_accepted_by_use_case(self, mock_fuel_repo, mock_vehicle_repo):
        """AddFuelUseCase uses _to_float_field which only rejects non-numeric strings; it
        does not enforce a minimum value. Zero liters is therefore accepted at the use-case
        layer, with validation of minimum meaningful quantities left to the form/route layer.
        This test documents the current (permissive) behavior."""
        uc = AddFuelUseCase(fuel_repo=mock_fuel_repo, vehicle_repo=mock_vehicle_repo)
        with patch("backend.application.fuel.AuditService"):
            uc.execute_instance(_valid_add_cmd(liters="0"))
        mock_fuel_repo.add.assert_called_once()

    def test_non_numeric_cost_raises_validation_error(self, mock_fuel_repo, mock_vehicle_repo):
        uc = AddFuelUseCase(fuel_repo=mock_fuel_repo, vehicle_repo=mock_vehicle_repo)
        with pytest.raises(ValidationError):
            uc.execute_instance(_valid_add_cmd(cost="bad"))

    def test_invalid_vehicle_raises_validation_error(self, mock_fuel_repo, mock_vehicle_repo):
        mock_vehicle_repo.get_active.return_value = None
        uc = AddFuelUseCase(fuel_repo=mock_fuel_repo, vehicle_repo=mock_vehicle_repo)
        with pytest.raises(ValidationError):
            uc.execute_instance(_valid_add_cmd())


class TestEditFuelUseCase:
    def test_edit_fuel_updates_repo(self, mock_fuel_repo, mock_vehicle_repo):
        mock_fuel_repo.get_by_id.return_value = {
            "id": 1,
            "vehicle_id": 1,
            "date": "2026-05-01",
            "driver": "Jan",
            "liters": 40.0,
            "added_by": "jan",
        }
        mock_vehicle_repo.get_active.return_value = {
            "id": 1,
            "name": "Fiat Ducato",
            "plate": "SBI 001",
        }
        uc = EditFuelUseCase(fuel_repo=mock_fuel_repo, vehicle_repo=mock_vehicle_repo)
        with patch("backend.application.fuel.AuditService"):
            uc.execute_instance(_valid_edit_cmd())
        mock_fuel_repo.update.assert_called_once()

    def test_edit_nonexistent_fuel_raises_not_found(self, mock_fuel_repo, mock_vehicle_repo):
        mock_fuel_repo.get_by_id.return_value = None
        uc = EditFuelUseCase(fuel_repo=mock_fuel_repo, vehicle_repo=mock_vehicle_repo)
        with pytest.raises(NotFoundError):
            uc.execute_instance(_valid_edit_cmd())

    def test_edit_by_non_owner_non_admin_raises_forbidden(self, mock_fuel_repo, mock_vehicle_repo):
        mock_fuel_repo.get_by_id.return_value = {
            "id": 1,
            "vehicle_id": 1,
            "date": "2026-05-01",
            "driver": "Jan",
            "liters": 40.0,
            "added_by": "jan",
        }
        uc = EditFuelUseCase(fuel_repo=mock_fuel_repo, vehicle_repo=mock_vehicle_repo)
        with pytest.raises(ForbiddenError):
            uc.execute_instance(_valid_edit_cmd(requester="other", is_admin=False))


class TestDeleteFuelUseCase:
    def test_delete_own_entry_succeeds(self, mock_fuel_repo):
        uc = DeleteFuelUseCase(fuel_repo=mock_fuel_repo)
        with patch("backend.application.fuel.AuditService"):
            uc.execute_instance(DeleteFuelCommand(entry_id=1, requester="jan", is_admin=False))
        mock_fuel_repo.delete.assert_called_once()

    def test_delete_others_entry_as_non_admin_raises_forbidden(self, mock_fuel_repo):
        mock_fuel_repo.delete.side_effect = ForbiddenError("Brak uprawnień")
        uc = DeleteFuelUseCase(fuel_repo=mock_fuel_repo)
        with pytest.raises(ForbiddenError):
            uc.execute_instance(DeleteFuelCommand(entry_id=1, requester="other", is_admin=False))

    def test_delete_others_entry_as_admin_succeeds(self, mock_fuel_repo):
        uc = DeleteFuelUseCase(fuel_repo=mock_fuel_repo)
        with patch("backend.application.fuel.AuditService"):
            uc.execute_instance(DeleteFuelCommand(entry_id=1, requester="other", is_admin=True))
        mock_fuel_repo.delete.assert_called_once_with(1, requester="other", is_admin=True)


class TestEditFuelUseCaseValidation:
    def _existing_entry(self):
        return {
            "id": 1,
            "vehicle_id": 1,
            "date": "2026-05-01",
            "driver": "Jan",
            "liters": 40.0,
            "added_by": "jan",
        }

    def test_edit_invalid_date_raises_validation_error(self, mock_fuel_repo, mock_vehicle_repo):
        mock_fuel_repo.get_by_id.return_value = self._existing_entry()
        uc = EditFuelUseCase(fuel_repo=mock_fuel_repo, vehicle_repo=mock_vehicle_repo)
        with pytest.raises(ValidationError):
            uc.execute_instance(_valid_edit_cmd(date_val="not-a-date"))

    def test_edit_missing_liters_raises_validation_error(self, mock_fuel_repo, mock_vehicle_repo):
        mock_fuel_repo.get_by_id.return_value = self._existing_entry()
        uc = EditFuelUseCase(fuel_repo=mock_fuel_repo, vehicle_repo=mock_vehicle_repo)
        with pytest.raises(ValidationError):
            uc.execute_instance(_valid_edit_cmd(liters=None))

    def test_edit_non_numeric_liters_raises_validation_error(
        self,
        mock_fuel_repo,
        mock_vehicle_repo,
    ):
        mock_fuel_repo.get_by_id.return_value = self._existing_entry()
        uc = EditFuelUseCase(fuel_repo=mock_fuel_repo, vehicle_repo=mock_vehicle_repo)
        with pytest.raises(ValidationError):
            uc.execute_instance(_valid_edit_cmd(liters="xyz"))

    def test_edit_non_numeric_cost_raises_validation_error(self, mock_fuel_repo, mock_vehicle_repo):
        mock_fuel_repo.get_by_id.return_value = self._existing_entry()
        uc = EditFuelUseCase(fuel_repo=mock_fuel_repo, vehicle_repo=mock_vehicle_repo)
        with pytest.raises(ValidationError):
            uc.execute_instance(_valid_edit_cmd(cost="bad"))

    def test_edit_invalid_vehicle_raises_validation_error(self, mock_fuel_repo, mock_vehicle_repo):
        mock_fuel_repo.get_by_id.return_value = self._existing_entry()
        mock_vehicle_repo.get_active.return_value = None
        uc = EditFuelUseCase(fuel_repo=mock_fuel_repo, vehicle_repo=mock_vehicle_repo)
        with pytest.raises(ValidationError):
            uc.execute_instance(_valid_edit_cmd())


class TestGetFuelUseCase:
    def test_get_fuel_returns_paginated_results(self, mock_fuel_repo):
        from backend.application.fuel import GetFuelQuery, GetFuelUseCase

        mock_fuel_repo.get_page.return_value = ([{"id": 1}], 1, 1, 1)
        uc = GetFuelUseCase(fuel_repo=mock_fuel_repo)
        entries, total, pages, page = uc.execute_instance(GetFuelQuery())
        assert entries == [{"id": 1}]
        assert total == 1

    def test_get_fuel_passes_filters_to_repo(self, mock_fuel_repo):
        from backend.application.fuel import GetFuelQuery, GetFuelUseCase

        mock_fuel_repo.get_page.return_value = ([], 0, 1, 1)
        uc = GetFuelUseCase(fuel_repo=mock_fuel_repo)
        uc.execute_instance(GetFuelQuery(vehicle_id="1", page=2))
        mock_fuel_repo.get_page.assert_called_once_with(
            vehicle_id="1", okres="", od="", do_="", page=2
        )


class TestGetFuelByIdUseCase:
    def test_get_by_id_returns_entry(self, mock_fuel_repo):
        from backend.application.fuel import GetFuelByIdUseCase

        mock_fuel_repo.get_by_id.return_value = {"id": 1, "liters": 40.0}
        uc = GetFuelByIdUseCase(fuel_repo=mock_fuel_repo)
        result = uc.execute_instance(1)
        assert result is not None
        assert result["id"] == 1

    def test_get_by_id_returns_none_when_not_found(self, mock_fuel_repo):
        from backend.application.fuel import GetFuelByIdUseCase

        mock_fuel_repo.get_by_id.return_value = None
        uc = GetFuelByIdUseCase(fuel_repo=mock_fuel_repo)
        result = uc.execute_instance(999)
        assert result is None
