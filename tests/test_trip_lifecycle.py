from unittest.mock import patch

import pytest

from backend.domain.trips import TripStatus
from backend.infrastructure.repositories.trips import TripRepository


@pytest.mark.parametrize("status", list(TripStatus))
def test_repository_persists_explicit_lifecycle(status):
    with (
        patch("backend.infrastructure.repositories.trips.get_db") as get_db,
        patch("backend.infrastructure.repositories.trips.get_cursor") as get_cursor,
        patch("backend.infrastructure.repositories.trips.invalidate_prefix"),
    ):
        cur = get_cursor.return_value.__enter__.return_value
        cur.fetchone.return_value = {"id": 5}
        result = TripRepository().add(
            vehicle_id=1,
            date_val="2026-05-01",
            driver="Jan",
            odo_start=100,
            odo_end=None,
            purpose="Akcja",
            notes="",
            added_by="jan",
            status=status,
        )
        assert result == 5
        assert cur.execute.call_args.args[1][-2] == status.value
        get_db.return_value.commit.assert_called_once()


def test_repository_rejects_unknown_lifecycle_before_accessing_database():
    with patch("backend.infrastructure.repositories.trips.get_db") as get_db:
        with pytest.raises(ValueError, match="not a valid TripStatus"):
            TripRepository().add(
                vehicle_id=1,
                date_val="2026-05-01",
                driver="Jan",
                odo_start=100,
                odo_end=None,
                purpose="Akcja",
                notes="",
                added_by="jan",
                status="UNKNOWN",  # type: ignore[arg-type]
            )
        get_db.assert_not_called()
