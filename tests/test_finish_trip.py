"""FinishTripUseCase validation and persistence contract (P0.3)."""

from unittest.mock import MagicMock, patch

import pytest

from backend.application import UseCaseFactory
from backend.application.trips import FinishTripCommand, FinishTripUseCase
from backend.domain.exceptions import ForbiddenError, NotFoundError, ValidationError


@pytest.fixture
def trip_repo():
    repo = MagicMock()
    repo.get_by_id.return_value = {
        "id": 42,
        "status": "ACTIVE",
        "odo_start": 1000,
        "odo_end": None,
        "time_end": None,
        "vehicle_id": 7,
    }
    repo.finish.return_value = {
        "id": 42,
        "status": "COMPLETED",
        "odo_end": 1010,
        "time_end": "09:15",
    }
    return repo


@pytest.fixture
def use_case(trip_repo):
    return FinishTripUseCase(trip_repo=trip_repo)


def make_command(**overrides):
    return FinishTripCommand(
        trip_id=str(overrides.get("trip_id", "42")),
        odo_end=str(overrides["odo_end"]) if "odo_end" in overrides else "1010",
        time_end=str(overrides["time_end"]) if "time_end" in overrides else "09:15",
        added_by=str(overrides["added_by"]) if "added_by" in overrides else "jan",
        equipment_used=overrides.get("equipment_used"),
        is_admin=bool(overrides.get("is_admin", False)),
    )


class TestFinishTripSuccess:
    @patch("backend.application.trips.AuditService.log")
    def test_updates_same_record_to_completed(self, mock_audit, use_case, trip_repo):
        assert use_case.execute_instance(make_command()) == 42

        trip_repo.get_by_id.assert_called_once_with(42)
        trip_repo.finish.assert_called_once_with(42, 1010, "09:15")
        mock_audit.assert_called_once()

    @patch("backend.application.trips.AuditService.log")
    def test_equal_odometer_is_allowed(self, _mock_audit, use_case, trip_repo):
        assert use_case.execute_instance(make_command(odo_end="1000")) == 42

        trip_repo.finish.assert_called_once_with(42, 1000, "09:15")

    @patch("backend.application.trips.AuditService.log")
    def test_normalizes_single_digit_hour(self, _mock_audit, use_case, trip_repo):
        use_case.execute_instance(make_command(time_end="9:05"))

        trip_repo.finish.assert_called_once_with(42, 1010, "09:05")

    @patch("backend.application.trips.AuditService.log")
    def test_does_not_finish_again_when_identical(self, mock_audit, use_case, trip_repo):
        trip_repo.get_by_id.return_value = {
            "id": 42,
            "status": "COMPLETED",
            "odo_end": 1010,
            "time_end": "09:15",
        }

        assert use_case.execute_instance(make_command()) == 42

        trip_repo.finish.assert_not_called()
        mock_audit.assert_not_called()

    @patch("backend.application.trips.AuditService.log")
    def test_race_result_is_accepted_when_identical(self, _mock_audit, use_case, trip_repo):
        trip_repo.finish.return_value = None
        trip_repo.get_by_id.side_effect = [
            {
                "id": 42,
                "status": "ACTIVE",
                "odo_start": 1000,
                "odo_end": None,
                "time_end": None,
                "vehicle_id": 7,
            },
            {
                "id": 42,
                "status": "COMPLETED",
                "odo_end": 1010,
                "time_end": "09:15",
            },
        ]

        assert use_case.execute_instance(make_command()) == 42

        trip_repo.finish.assert_called_once_with(42, 1010, "09:15")

    @patch("backend.application.trips.AuditService.log")
    def test_missing_start_odometer_does_not_block_finish(self, _mock_audit, use_case, trip_repo):
        trip_repo.get_by_id.return_value = {
            "id": 42,
            "status": "ACTIVE",
            "odo_start": None,
            "odo_end": None,
            "time_end": None,
            "vehicle_id": 7,
        }

        assert use_case.execute_instance(make_command()) == 42


class TestFinishTripValidation:
    def test_requires_trip_id(self, use_case, trip_repo):
        with pytest.raises(ValidationError, match="identyfikator"):
            use_case.execute_instance(make_command(trip_id=""))

        trip_repo.finish.assert_not_called()

    def test_requires_positive_trip_id(self, use_case, trip_repo):
        with pytest.raises(ValidationError, match="identyfikator"):
            use_case.execute_instance(make_command(trip_id="0"))

        trip_repo.finish.assert_not_called()

    def test_rejects_unknown_trip(self, use_case, trip_repo):
        trip_repo.get_by_id.return_value = None

        with pytest.raises(NotFoundError, match="Nie znaleziono"):
            use_case.execute_instance(make_command())

        trip_repo.finish.assert_not_called()

    def test_rejects_trip_that_is_not_active(self, use_case, trip_repo):
        trip_repo.get_by_id.return_value = {
            "id": 42,
            "status": "COMPLETED",
            "odo_end": 1000,
            "time_end": "08:00",
        }

        with pytest.raises(ValidationError, match="już zakończony"):
            use_case.execute_instance(make_command())

        trip_repo.finish.assert_not_called()

    def test_rejects_trip_with_unsupported_status(self, use_case, trip_repo):
        trip_repo.get_by_id.return_value = {
            "id": 42,
            "status": "DRAFT",
            "odo_start": 1000,
        }

        with pytest.raises(ValidationError, match="nie jest aktywny"):
            use_case.execute_instance(make_command())

        trip_repo.finish.assert_not_called()

    @pytest.mark.parametrize("odo", [None, "", "0", "-5", "abc"])
    def test_requires_positive_end_odometer(self, use_case, trip_repo, odo):
        with pytest.raises(ValidationError, match="Km koniec"):
            use_case.execute_instance(make_command(odo_end=odo))

        trip_repo.finish.assert_not_called()

    def test_rejects_end_below_start(self, use_case, trip_repo):
        with pytest.raises(ValidationError, match="mniejszy"):
            use_case.execute_instance(make_command(odo_end="999"))

        trip_repo.finish.assert_not_called()

    @pytest.mark.parametrize("time_value", [None, "", "25:00", "08:60", "8", "abc"])
    def test_rejects_invalid_end_time(self, use_case, trip_repo, time_value):
        with pytest.raises(ValidationError, match="Godzina"):
            use_case.execute_instance(make_command(time_end=time_value))

        trip_repo.finish.assert_not_called()

    def test_rejects_different_values_after_completion(self, use_case, trip_repo):
        trip_repo.get_by_id.return_value = {
            "id": 42,
            "status": "COMPLETED",
            "odo_end": 1000,
            "time_end": "08:00",
        }

        with pytest.raises(ValidationError, match="już zakończony"):
            use_case.execute_instance(make_command())

        trip_repo.finish.assert_not_called()

    def test_rejects_race_when_completed_with_different_values(self, use_case, trip_repo):
        trip_repo.finish.return_value = None
        trip_repo.get_by_id.side_effect = [
            {
                "id": 42,
                "status": "ACTIVE",
                "odo_start": 1000,
                "odo_end": None,
                "time_end": None,
                "vehicle_id": 7,
            },
            {
                "id": 42,
                "status": "COMPLETED",
                "odo_end": 999,
                "time_end": "08:00",
            },
        ]

        with pytest.raises(ValidationError, match="już zakończony"):
            use_case.execute_instance(make_command())

    def test_rejects_race_when_row_disappears(self, use_case, trip_repo):
        trip_repo.finish.return_value = None
        trip_repo.get_by_id.side_effect = [
            {
                "id": 42,
                "status": "ACTIVE",
                "odo_start": 1000,
                "odo_end": None,
                "time_end": None,
                "vehicle_id": 7,
            },
            None,
        ]

        with pytest.raises(ValidationError, match="Nie udało się"):
            use_case.execute_instance(make_command())

    @pytest.mark.parametrize("field", ["added_by"])
    def test_rejects_missing_actor(self, use_case, trip_repo, field):
        with pytest.raises(ValidationError):
            use_case.execute_instance(make_command(**{field: "  "}))

        trip_repo.finish.assert_not_called()


class TestFinishTripAuthorization:
    def _trip_owned_by_jan(self, trip_repo):
        trip_repo.get_by_id.return_value = {
            "id": 42,
            "status": "ACTIVE",
            "odo_start": 1000,
            "added_by": "jan",
        }

    @patch("backend.application.trips.AuditService.log")
    def test_non_owner_cannot_finish(self, _mock_audit, use_case, trip_repo):
        self._trip_owned_by_jan(trip_repo)

        with pytest.raises(ForbiddenError, match="uprawnień"):
            use_case.execute_instance(make_command(added_by="peter"))

        trip_repo.finish.assert_not_called()

    @patch("backend.application.trips.AuditService.log")
    def test_owner_can_finish(self, _mock_audit, use_case, trip_repo):
        self._trip_owned_by_jan(trip_repo)

        assert use_case.execute_instance(make_command(added_by="jan")) == 42

    @patch("backend.application.trips.AuditService.log")
    def test_admin_can_finish_someone_elses_trip(self, _mock_audit, use_case, trip_repo):
        self._trip_owned_by_jan(trip_repo)

        assert use_case.execute_instance(make_command(added_by="admin", is_admin=True)) == 42

    @patch("backend.application.trips.AuditService.log")
    def test_completed_replay_acknowledged_for_non_owner(self, _mock_audit, use_case, trip_repo):
        """Already-applied finish (lost reply) is acknowledged, not refused."""
        trip_repo.get_by_id.return_value = {
            "id": 42,
            "status": "COMPLETED",
            "odo_end": 1010,
            "time_end": "09:15",
            "added_by": "jan",
        }

        assert use_case.execute_instance(make_command(added_by="peter")) == 42
        trip_repo.finish.assert_not_called()


class TestFinishTripFactory:
    def test_factory_returns_finish_trip_use_case(self):
        assert isinstance(UseCaseFactory.get_finish_trip_use_case(), FinishTripUseCase)
