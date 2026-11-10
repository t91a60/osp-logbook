from unittest.mock import MagicMock

import pytest

from backend.application import UseCaseFactory
from backend.application.corrections import CorrectTripCommand, CorrectTripUseCase
from backend.domain.exceptions import NotFoundError, ValidationError


def test_correct_trip_use_case_delegates_to_repository():
    repo = MagicMock()
    repo.apply_trip_odo_correction.return_value = {
        "trip_id": 5,
        "old": {"odo_end": 100},
        "new": {"odo_end": 110},
    }
    uc = CorrectTripUseCase(correction_repo=repo)
    cmd = CorrectTripCommand(
        trip_id="5", new_odo_end="110", reason="Blad odczytu", added_by="admin", is_admin=True
    )
    assert uc.execute_instance(cmd)["trip_id"] == 5
    repo.apply_trip_odo_correction.assert_called_once_with(
        trip_id=5, new_odo_end=110, reason="Blad odczytu", actor="admin", is_admin=True
    )


def test_correct_trip_requires_reason():
    repo = MagicMock()
    uc = CorrectTripUseCase(correction_repo=repo)
    cmd = CorrectTripCommand(
        trip_id="5", new_odo_end="110", reason="  ", added_by="admin", is_admin=True
    )
    with pytest.raises(ValidationError):
        uc.execute_instance(cmd)
    repo.apply_trip_odo_correction.assert_not_called()


def test_correct_trip_rejects_invalid_trip_id():
    repo = MagicMock()
    uc = CorrectTripUseCase(correction_repo=repo)
    cmd = CorrectTripCommand(
        trip_id="abc", new_odo_end="110", reason="powod", added_by="admin", is_admin=True
    )
    with pytest.raises(ValidationError):
        uc.execute_instance(cmd)


def test_correct_trip_propagates_not_found():
    repo = MagicMock()
    repo.apply_trip_odo_correction.side_effect = NotFoundError("Nie znaleziono wyjazdu.")
    uc = CorrectTripUseCase(correction_repo=repo)
    cmd = CorrectTripCommand(
        trip_id="5", new_odo_end="110", reason="powod", added_by="admin", is_admin=True
    )
    with pytest.raises(NotFoundError):
        uc.execute_instance(cmd)


def test_factory_returns_correct_trip_use_case():
    assert isinstance(UseCaseFactory.get_correct_trip_use_case(), CorrectTripUseCase)
