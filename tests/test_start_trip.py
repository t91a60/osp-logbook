"""StartTripUseCase validation and persistence contract (P0.2)."""

from unittest.mock import MagicMock, patch

import pytest
from psycopg2 import IntegrityError

from backend.application import UseCaseFactory
from backend.application.trips import StartTripCommand, StartTripUseCase
from backend.domain.exceptions import ValidationError
from backend.domain.trips import TripStatus


@pytest.fixture
def trip_repo():
    repo = MagicMock()
    repo.add.return_value = 42
    repo.get_active_by_vehicle.return_value = None
    return repo


@pytest.fixture
def vehicle_repo():
    repo = MagicMock()
    repo.get_active.return_value = {"id": 7, "name": "Fiat"}
    repo.get_last_km.return_value = (1000, "2026-05-01")
    return repo


def make_command(**overrides):
    values = {
        "vehicle_id": "7",
        "driver": "Jan",
        "date_val": "2026-05-01",
        "time_start": "08:30",
        "odo_start": "1001",
        "purpose": "Akcja",
        "notes": "",
        "added_by": "jan",
    }
    values.update(overrides)
    return StartTripCommand(**values)


@pytest.fixture
def use_case(trip_repo, vehicle_repo):
    return StartTripUseCase(trip_repo=trip_repo, vehicle_repo=vehicle_repo)


class TestStartTripSuccess:
    @patch("backend.application.trips.AuditService.log")
    def test_persists_active_trip_with_start_odometer(self, mock_audit, use_case, trip_repo):
        assert use_case.execute_instance(make_command()) == 42

        trip_repo.get_active_by_vehicle.assert_called_once_with(7)
        trip_repo.add.assert_called_once()
        kwargs = trip_repo.add.call_args.kwargs
        assert kwargs["vehicle_id"] == 7
        assert kwargs["odo_start"] == 1001
        assert kwargs["odo_end"] is None
        assert kwargs["status"] is TripStatus.ACTIVE
        assert kwargs["time_start"] == "08:30"
        mock_audit.assert_called_once()

    @patch("backend.application.trips.AuditService.log")
    def test_normalizes_single_digit_hour(self, _mock_audit, use_case, trip_repo):
        use_case.execute_instance(make_command(time_start="8:05"))

        assert trip_repo.add.call_args.kwargs["time_start"] == "08:05"

    @patch("backend.application.trips.AuditService.log")
    def test_equal_to_last_known_odometer_is_allowed(self, _mock_audit, use_case):
        assert use_case.execute_instance(make_command(odo_start="1000")) == 42

    @patch("backend.application.trips.AuditService.log")
    def test_accepts_vehicle_without_previous_odometer(self, _mock_audit, use_case, vehicle_repo):
        vehicle_repo.get_last_km.return_value = (None, None)

        assert use_case.execute_instance(make_command()) == 42


class TestStartTripValidation:
    @pytest.mark.parametrize("odo", [None, "", "0", "-5", "abc"])
    def test_requires_positive_start_odometer(self, use_case, trip_repo, odo):
        with pytest.raises(ValidationError, match="Km start"):
            use_case.execute_instance(make_command(odo_start=odo))

        trip_repo.add.assert_not_called()

    def test_rejects_odometer_below_last_known(self, use_case, trip_repo):
        with pytest.raises(ValidationError, match="ostatni znany licznik"):
            use_case.execute_instance(make_command(odo_start="999"))

        trip_repo.add.assert_not_called()

    def test_rejects_unknown_or_inactive_vehicle(self, use_case, vehicle_repo, trip_repo):
        vehicle_repo.get_active.return_value = None

        with pytest.raises(ValidationError, match="Nieprawidłowy pojazd"):
            use_case.execute_instance(make_command())

        trip_repo.add.assert_not_called()

    def test_rejects_second_active_trip_for_same_vehicle(self, use_case, trip_repo):
        trip_repo.get_active_by_vehicle.return_value = {"id": 1, "status": "ACTIVE"}

        with pytest.raises(ValidationError, match="aktywny wyjazd"):
            use_case.execute_instance(make_command())

        trip_repo.add.assert_not_called()

    def test_rejects_race_duplicate_enforced_by_database(self, use_case, trip_repo):
        trip_repo.add.side_effect = IntegrityError("unique violation")

        with pytest.raises(ValidationError, match="aktywny wyjazd"):
            use_case.execute_instance(make_command())

    @pytest.mark.parametrize("field", ["driver", "purpose", "added_by"])
    def test_rejects_missing_required_text(self, use_case, trip_repo, field):
        with pytest.raises(ValidationError):
            use_case.execute_instance(make_command(**{field: "  "}))

        trip_repo.add.assert_not_called()

    @pytest.mark.parametrize("time_value", [None, "", "25:00", "08:60", "8", "abc"])
    def test_rejects_invalid_start_time(self, use_case, trip_repo, time_value):
        with pytest.raises(ValidationError, match="Godzina rozpoczęcia"):
            use_case.execute_instance(make_command(time_start=time_value))

        trip_repo.add.assert_not_called()

    def test_rejects_invalid_start_date(self, use_case, trip_repo):
        with pytest.raises(ValidationError, match="Data"):
            use_case.execute_instance(make_command(date_val="2026-02-30"))

        trip_repo.add.assert_not_called()


class TestStartTripFactory:
    def test_factory_returns_start_trip_use_case(self):
        assert isinstance(UseCaseFactory.get_start_trip_use_case(), StartTripUseCase)

    @patch("backend.application.trips.AuditService.log")
    def test_returns_existing_trip_for_same_mutation_id(self, mock_audit, use_case, trip_repo):
        trip_repo.get_by_client_mutation_id.return_value = {
            "id": 77,
            "added_by": make_command().added_by,
        }

        mutation_id = "123e4567-e89b-12d3-a456-426614174000"
        assert use_case.execute_instance(make_command(client_mutation_id=mutation_id)) == 77

        trip_repo.get_by_client_mutation_id.assert_called_once_with(
            "123e4567-e89b-12d3-a456-426614174000"
        )
        trip_repo.add.assert_not_called()
        mock_audit.assert_not_called()

    def test_rejects_invalid_mutation_id(self, use_case, trip_repo):
        with pytest.raises(ValidationError, match="identyfikator operacji"):
            use_case.execute_instance(make_command(client_mutation_id="not-a-uuid"))

        trip_repo.add.assert_not_called()
