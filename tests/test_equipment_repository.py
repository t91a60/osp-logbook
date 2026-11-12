from unittest.mock import MagicMock, patch

from backend.infrastructure.repositories.equipment import EquipmentRepository


def test_list_filters_by_vehicle():
    with (
        patch("backend.infrastructure.repositories.equipment.get_db") as get_db,
        patch("backend.infrastructure.repositories.equipment.get_cursor") as get_cursor,
    ):
        conn = MagicMock()
        get_db.return_value = conn
        cur = MagicMock()
        get_cursor.return_value = cur
        cur.fetchall.return_value = [{"id": 1, "name": "Pompa"}]

        assert EquipmentRepository().list(vehicle_id=3) == [{"id": 1, "name": "Pompa"}]

        sql, params = cur.execute.call_args.args
        assert "vehicle_id = %s" in sql
        assert params == [3]
        cur.close.assert_called_once()


def test_retire_sets_active_false():
    with (
        patch("backend.infrastructure.repositories.equipment.get_db") as get_db,
        patch("backend.infrastructure.repositories.equipment.get_cursor") as get_cursor,
    ):
        conn = MagicMock()
        get_db.return_value = conn
        cur = MagicMock()
        get_cursor.return_value = cur

        EquipmentRepository().retire(9)

        sql, params = cur.execute.call_args.args
        assert "active = FALSE" in sql
        assert params == (9,)
        conn.commit.assert_called_once()
        cur.close.assert_called_once()


def test_active_for_vehicle_filters_active():
    with (
        patch("backend.infrastructure.repositories.equipment.get_db") as get_db,
        patch("backend.infrastructure.repositories.equipment.get_cursor") as get_cursor,
    ):
        conn = MagicMock()
        get_db.return_value = conn
        cur = MagicMock()
        get_cursor.return_value = cur
        cur.fetchall.return_value = []

        assert EquipmentRepository().active_for_vehicle(2) == []

        sql, params = cur.execute.call_args.args
        assert "active = TRUE" in sql
        assert params == (2,)
