"""Regression tests for dashboard cache invalidation on writes.

``DashboardRepository`` methods are cached under
``backend.infrastructure.repositories.dashboard...`` keys with the
``dashboard`` tag, so clearing the legacy ``dashboard:`` prefix alone leaves
them stale.  A write through Trip/Fuel/Maintenance must clear the tag too.
"""

from unittest.mock import MagicMock, patch

import pytest

from backend.infrastructure.cache.redis_cache import RedisCache
from backend.infrastructure.repositories.dashboard import DashboardRepository
from backend.infrastructure.repositories.fuel import FuelRepository
from backend.infrastructure.repositories.maintenance import MaintenanceRepository
from backend.infrastructure.repositories.trips import TripRepository
from backend.services import cache_service


@pytest.fixture()
def in_memory_cache(monkeypatch):
    """Isolate the module-level cache so the test never touches Redis."""
    monkeypatch.delenv("REDIS_URL", raising=False)
    cache = RedisCache(url=None)
    monkeypatch.setattr(cache_service, "cache", cache)
    return cache


def _add_trip() -> None:
    with (
        patch("backend.infrastructure.repositories.trips.get_db"),
        patch("backend.infrastructure.repositories.trips.get_cursor") as get_cursor,
    ):
        cur = MagicMock()
        cur.fetchone.return_value = {"id": 1}
        get_cursor.return_value.__enter__.return_value = cur
        TripRepository().add(
            vehicle_id=1,
            date_val="2026-01-01",
            driver="Jan",
            odo_start=1000,
            odo_end=1100,
            purpose="Test",
            notes="",
            added_by="jan",
        )


def _add_fuel() -> None:
    with (
        patch("backend.infrastructure.repositories.fuel.get_db"),
        patch("backend.infrastructure.repositories.fuel.get_cursor") as get_cursor,
    ):
        get_cursor.return_value.__enter__.return_value = MagicMock()
        FuelRepository().add(
            vehicle_id=1,
            date_val="2026-01-01",
            driver="Jan",
            odometer=1100,
            liters=40,
            cost=300,
            notes="",
            added_by="jan",
        )


def _add_maintenance() -> None:
    with (
        patch("backend.infrastructure.repositories.maintenance.get_db"),
        patch("backend.infrastructure.repositories.maintenance.get_cursor") as get_cursor,
    ):
        get_cursor.return_value.__enter__.return_value = MagicMock()
        MaintenanceRepository().add(
            vehicle_id=1,
            date_val="2026-01-01",
            odometer=1100,
            description="Przegląd",
            cost=200,
            notes="",
            added_by="jan",
            status="pending",
            priority="medium",
            due_date=None,
        )


@pytest.mark.parametrize(
    "writer",
    [_add_trip, _add_fuel, _add_maintenance],
    ids=["trip", "fuel", "maintenance"],
)
def test_write_invalidates_cached_dashboard_vehicle_cards(writer, in_memory_cache):
    repo = DashboardRepository()
    first_cur = MagicMock()
    first_cur.fetchall.return_value = [{"id": 1, "last_km": 1000}]

    assert repo.get_vehicle_cards(cur=first_cur) == [{"id": 1, "last_km": 1000}]

    # Second read is served from cache: the cursor must not be touched.
    cached_cur = MagicMock()
    cached_cur.fetchall.return_value = [{"id": 1, "last_km": 9999}]
    assert repo.get_vehicle_cards(cur=cached_cur) == [{"id": 1, "last_km": 1000}]
    cached_cur.execute.assert_not_called()

    writer()

    fresh_cur = MagicMock()
    fresh_cur.fetchall.return_value = [{"id": 1, "last_km": 2000}]
    assert repo.get_vehicle_cards(cur=fresh_cur) == [{"id": 1, "last_km": 2000}]
    fresh_cur.execute.assert_called_once()


@pytest.mark.parametrize(
    "writer",
    [_add_trip, _add_fuel, _add_maintenance],
    ids=["trip", "fuel", "maintenance"],
)
def test_tag_invalidation_failure_does_not_skip_last_km_eviction(writer, in_memory_cache):
    """The tag clear runs last, so its failure cannot leave a stale last-km entry."""
    evicted: list[str] = []

    def record(prefix):
        evicted.append(prefix)

    with (
        patch("backend.infrastructure.repositories.trips.invalidate_prefix", side_effect=record),
        patch("backend.infrastructure.repositories.fuel.invalidate_prefix", side_effect=record),
        patch(
            "backend.infrastructure.repositories.maintenance.invalidate_prefix",
            side_effect=record,
        ),
        patch(
            "backend.infrastructure.repositories.trips.invalidate_tags",
            side_effect=RuntimeError("redis down"),
        ),
        patch(
            "backend.infrastructure.repositories.fuel.invalidate_tags",
            side_effect=RuntimeError("redis down"),
        ),
        patch(
            "backend.infrastructure.repositories.maintenance.invalidate_tags",
            side_effect=RuntimeError("redis down"),
        ),
    ):
        writer()

    assert "api:last_km:1" in evicted
