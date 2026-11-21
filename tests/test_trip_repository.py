from unittest.mock import MagicMock, patch

import pytest

from backend.domain.exceptions import ForbiddenError, NotFoundError, ValidationError
from backend.infrastructure.repositories.trips import TripRepository


class TestTripRepositoryAdd:
    @patch("backend.infrastructure.repositories.trips.invalidate_prefix")
    @patch("backend.infrastructure.repositories.trips.get_cursor")
    @patch("backend.infrastructure.repositories.trips.get_db")
    def test_legacy_add_explicitly_persists_completed_status(
        self, mock_get_db, mock_get_cursor, mock_invalidate
    ):
        cur = mock_get_cursor.return_value.__enter__.return_value
        cur.fetchone.return_value = {"id": 42}

        assert (
            TripRepository().add(
                vehicle_id=1,
                date_val="2026-05-01",
                driver="Jan",
                odo_start=None,
                odo_end=None,
                purpose="Historyczny wpis",
                notes="Brak odczytu",
                added_by="jan",
            )
            == 42
        )

        sql, params = cur.execute.call_args.args
        assert "status" in sql
        assert params[-2] == "COMPLETED"
        mock_get_db.return_value.commit.assert_called_once()

    @patch("backend.infrastructure.repositories.trips.get_cursor")
    @patch("backend.infrastructure.repositories.trips.get_db")
    def test_add_with_equipment(self, mock_get_db, mock_get_cursor):
        repo = TripRepository()
        mock_conn = MagicMock()
        mock_get_db.return_value = mock_conn
        mock_cur = MagicMock()
        mock_get_cursor.return_value = mock_cur
        mock_cur.__enter__ = MagicMock(return_value=mock_cur)
        mock_cur.__exit__ = MagicMock(return_value=False)
        mock_cur.fetchone.side_effect = [
            {"id": 42},
            {
                "id": 2,
                "vehicle_id": 1,
                "name": "Pompa",
                "category": "Hydraulika",
                "unit": "szt",
                "quantity": 1,
                "active": True,
                "track_runtime": True,
            },
        ]

        trip_id = repo.add(
            vehicle_id="1",
            date_val="2024-01-01",
            driver="Jan",
            odo_start="100",
            odo_end="150",
            purpose="Test",
            notes="",
            added_by="admin",
            equipment_used=[{"equipment_id": 2, "quantity_used": 1, "minutes_used": 20}],
        )

        assert trip_id == 42
        mock_cur.execute.assert_called()
        mock_cur.executemany.assert_called_once()
        mock_conn.commit.assert_called_once()

    @patch("backend.infrastructure.repositories.trips.get_cursor")
    @patch("backend.infrastructure.repositories.trips.get_db")
    def test_add_rolls_back_when_equipment_does_not_exist(self, mock_get_db, mock_get_cursor):
        repo = TripRepository()
        mock_conn = MagicMock()
        mock_get_db.return_value = mock_conn
        mock_cur = MagicMock()
        mock_get_cursor.return_value = mock_cur
        mock_cur.__enter__ = MagicMock(return_value=mock_cur)
        mock_cur.__exit__ = MagicMock(return_value=False)
        # 1st fetchone: trip RETURNING id; 2nd fetchone: equipment SELECT -> missing
        mock_cur.fetchone.side_effect = [{"id": 42}, None]

        with pytest.raises(ValidationError, match="nie jest dostępny"):
            repo.add(
                vehicle_id="1",
                date_val="2024-01-01",
                driver="Jan",
                odo_start="100",
                odo_end="150",
                purpose="Test",
                notes="",
                added_by="admin",
                equipment_used=[{"equipment_id": 999, "quantity_used": 1, "minutes_used": 20}],
            )

        mock_cur.executemany.assert_not_called()
        mock_conn.commit.assert_not_called()
        mock_conn.rollback.assert_called_once()

    @patch("backend.infrastructure.repositories.trips.get_cursor")
    @patch("backend.infrastructure.repositories.trips.get_db")
    def test_add_rolls_back_on_error(self, mock_get_db, mock_get_cursor):
        repo = TripRepository()
        mock_conn = MagicMock()
        mock_get_db.return_value = mock_conn
        mock_cur = MagicMock()
        mock_get_cursor.return_value = mock_cur
        mock_cur.__enter__ = MagicMock(return_value=mock_cur)
        mock_cur.__exit__ = MagicMock(return_value=False)
        mock_cur.execute.side_effect = RuntimeError("db error")

        with pytest.raises(RuntimeError, match="db error"):
            repo.add(
                vehicle_id="1",
                date_val="2024-01-01",
                driver="Jan",
                odo_start="100",
                odo_end="150",
                purpose="Test",
                notes="",
                added_by="admin",
            )

        mock_conn.rollback.assert_called_once()


class TestTripRepositoryQueries:
    @patch("backend.infrastructure.repositories.trips.paginate")
    @patch("backend.infrastructure.repositories.trips.get_cursor")
    @patch("backend.infrastructure.repositories.trips.get_db")
    def test_get_page_uses_paginate(self, mock_get_db, mock_get_cursor, mock_paginate):
        repo = TripRepository()
        mock_conn = MagicMock()
        mock_get_db.return_value = mock_conn
        mock_cur = MagicMock()
        mock_get_cursor.return_value = mock_cur
        mock_paginate.return_value = ([{"id": 1}], 1, 1, 1)

        entries, total, total_pages, page = repo.get_page(vehicle_id="1", page=1)

        assert entries == [{"id": 1}]
        assert total == 1
        assert total_pages == 1
        assert page == 1
        count_sql = mock_paginate.call_args.args[2]
        base_sql = mock_paginate.call_args.args[4]
        assert "t.deleted_at IS NULL" in count_sql
        assert "t.deleted_at IS NULL" in base_sql
        mock_cur.close.assert_called_once()

    @patch("backend.infrastructure.repositories.vehicles.get_cursor")
    @patch("backend.infrastructure.repositories.vehicles.get_db")
    def test_get_active_vehicle(self, mock_get_db_vehicle, mock_get_cursor_vehicle):
        mock_conn = MagicMock()
        mock_get_db_vehicle.return_value = mock_conn
        mock_cur = MagicMock()
        mock_get_cursor_vehicle.return_value = mock_cur
        mock_cur.fetchone.return_value = {"id": 1}

        from backend.infrastructure.repositories.vehicles import VehicleRepository

        vehicle = VehicleRepository().get_active("1")

        assert vehicle == {"id": 1}
        mock_cur.close.assert_called_once()

    @patch("backend.infrastructure.repositories.trips.get_cursor")
    @patch("backend.infrastructure.repositories.trips.get_db")
    def test_get_by_id_returns_row(self, mock_get_db, mock_get_cursor):
        repo = TripRepository()
        mock_conn = MagicMock()
        mock_get_db.return_value = mock_conn
        mock_cur = MagicMock()
        mock_get_cursor.return_value = mock_cur
        mock_cur.fetchone.return_value = {"id": 7, "vname": "Auto 1"}

        row = repo.get_by_id(7)

        assert row == {"id": 7, "vname": "Auto 1"}
        mock_cur.execute.assert_called_once()
        assert "t.deleted_at IS NULL" in mock_cur.execute.call_args.args[0]
        mock_cur.close.assert_called_once()


class TestTripRepositoryDelete:
    @patch("backend.infrastructure.repositories.trips.invalidate_prefix")
    @patch("backend.infrastructure.repositories.trips.get_cursor")
    @patch("backend.infrastructure.repositories.trips.get_db")
    def test_delete_not_found_raises(self, mock_get_db, mock_get_cursor, mock_invalidate):
        repo = TripRepository()
        mock_conn = MagicMock()
        mock_get_db.return_value = mock_conn
        mock_cur = MagicMock()
        mock_get_cursor.return_value = mock_cur
        mock_cur.fetchone.return_value = None

        with pytest.raises(NotFoundError):
            repo.delete(1, requester="jan")

        mock_conn.rollback.assert_called_once()
        mock_cur.close.assert_called_once()

    @patch("backend.infrastructure.repositories.trips.get_cursor")
    @patch("backend.infrastructure.repositories.trips.get_db")
    def test_delete_forbidden_raises(self, mock_get_db, mock_get_cursor):
        repo = TripRepository()
        mock_conn = MagicMock()
        mock_get_db.return_value = mock_conn
        mock_cur = MagicMock()
        mock_get_cursor.return_value = mock_cur
        mock_cur.fetchone.return_value = {"id": 1, "added_by": "admin"}

        with pytest.raises(ForbiddenError):
            repo.delete(1, requester="jan", is_admin=False)

        mock_conn.rollback.assert_called_once()
        mock_cur.close.assert_called_once()

    @patch("backend.infrastructure.repositories.trips.invalidate_prefix")
    @patch("backend.infrastructure.repositories.trips.get_cursor")
    @patch("backend.infrastructure.repositories.trips.get_db")
    def test_delete_success_for_owner(self, mock_get_db, mock_get_cursor, mock_invalidate):
        repo = TripRepository()
        mock_conn = MagicMock()
        mock_get_db.return_value = mock_conn
        mock_cur = MagicMock()
        mock_get_cursor.return_value = mock_cur
        mock_cur.fetchone.return_value = {"id": 1, "vehicle_id": 7, "added_by": "jan"}

        repo.delete(1, requester="jan", is_admin=False)

        assert mock_cur.execute.call_count == 3
        assert "SET deleted_at = CURRENT_TIMESTAMP" in mock_cur.execute.call_args_list[1].args[0]
        assert "UPDATE trip_equipment" in mock_cur.execute.call_args_list[2].args[0]
        mock_conn.commit.assert_called_once()
        mock_invalidate.assert_any_call("dashboard:")
        mock_invalidate.assert_any_call("api:last_km:7")
        mock_cur.close.assert_called_once()


class TestTripRepositoryGetActiveByVehicle:
    @patch("backend.infrastructure.repositories.trips.get_cursor")
    @patch("backend.infrastructure.repositories.trips.get_db")
    def test_returns_active_trip_row(self, mock_get_db, mock_get_cursor):
        mock_get_db.return_value = MagicMock()
        mock_cur = MagicMock()
        mock_get_cursor.return_value = mock_cur
        mock_cur.fetchone.return_value = {"id": 5, "status": "ACTIVE"}

        assert TripRepository().get_active_by_vehicle(7) == {"id": 5, "status": "ACTIVE"}

        sql, params = mock_cur.execute.call_args.args
        assert "status = %s" in sql
        assert params == (7, "ACTIVE")
        mock_cur.close.assert_called_once()


class TestTripRepositoryFinish:
    @patch("backend.infrastructure.repositories.trips.invalidate_prefix")
    @patch("backend.infrastructure.repositories.trips.get_cursor")
    @patch("backend.infrastructure.repositories.trips.get_db")
    def test_finish_updates_active_trip_and_invalidates_cache(
        self, mock_get_db, mock_get_cursor, mock_invalidate
    ):
        mock_conn = MagicMock()
        mock_get_db.return_value = mock_conn
        mock_cur = MagicMock()
        mock_get_cursor.return_value = mock_cur
        mock_cur.fetchone.return_value = {
            "id": 42,
            "vehicle_id": 7,
            "status": "COMPLETED",
        }

        assert TripRepository().finish(42, "1010", "09:15") == {
            "id": 42,
            "vehicle_id": 7,
            "status": "COMPLETED",
        }

        sql, params = mock_cur.execute.call_args.args
        assert "UPDATE trips" in sql
        assert "status = %s" in sql
        assert "RETURNING" in sql
        assert params == (1010, "09:15", "COMPLETED", None, None, 42, "ACTIVE")
        mock_conn.commit.assert_called_once()
        mock_invalidate.assert_any_call("dashboard:")
        mock_invalidate.assert_any_call("api:last_km:7")
        mock_cur.close.assert_called_once()

    @patch("backend.infrastructure.repositories.trips.get_cursor")
    @patch("backend.infrastructure.repositories.trips.get_db")
    def test_finish_returns_none_when_no_active_row(self, mock_get_db, mock_get_cursor):
        mock_get_db.return_value = MagicMock()
        mock_cur = MagicMock()
        mock_get_cursor.return_value = mock_cur
        mock_cur.fetchone.return_value = None

        assert TripRepository().finish(42, 1010, "09:15") is None

        mock_cur.close.assert_called_once()


class TestTripRepositoryMutationLookup:
    @patch("backend.infrastructure.repositories.trips.get_cursor")
    @patch("backend.infrastructure.repositories.trips.get_db")
    def test_returns_trip_for_mutation_id(self, mock_get_db, mock_get_cursor):
        mock_get_db.return_value = MagicMock()
        mock_cur = MagicMock()
        mock_get_cursor.return_value = mock_cur
        mock_cur.fetchone.return_value = {"id": 5, "status": "ACTIVE"}

        assert TripRepository().get_by_client_mutation_id(
            "123e4567-e89b-12d3-a456-426614174000"
        ) == {
            "id": 5,
            "status": "ACTIVE",
        }

        sql, params = mock_cur.execute.call_args.args
        assert "client_mutation_id" in sql
        assert params == ("123e4567-e89b-12d3-a456-426614174000",)
        mock_cur.close.assert_called_once()

    @patch("backend.infrastructure.repositories.trips.get_cursor")
    @patch("backend.infrastructure.repositories.trips.get_db")
    def test_returns_none_for_empty_mutation_id(self, mock_get_db, mock_get_cursor):
        assert TripRepository().get_by_client_mutation_id(None) is None
        mock_get_db.assert_not_called()
