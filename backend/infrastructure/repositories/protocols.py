from __future__ import annotations

from collections.abc import Callable
from typing import Any, Protocol

from backend.domain.trips import TripStatus


class DashboardRepositoryProtocol(Protocol):
    def get_vehicle_cards(self, cur: Any | None = None) -> list[dict[str, Any]]: ...

    def get_recent_trips(self, limit: int = 6, cur: Any | None = None) -> list[dict[str, Any]]: ...

    def get_recent_fuel(self, limit: int = 4, cur: Any | None = None) -> list[dict[str, Any]]: ...

    def get_aggregate_stats(self, cur: Any | None = None) -> dict[str, int]: ...


class ReportRepositoryProtocol(Protocol):
    def get_trip_entries(
        self,
        first_day: str,
        last_day: str,
        vid: int = 0,
        cur: Any | None = None,
    ) -> list[dict[str, Any]]: ...

    def get_total_km(
        self,
        first_day: str,
        last_day: str,
        vid: int = 0,
        cur: Any | None = None,
    ) -> int: ...

    def get_trip_summary(
        self,
        first_day: str,
        last_day: str,
        vid: int = 0,
        cur: Any | None = None,
    ) -> list[dict[str, Any]]: ...

    def get_fuel_summary(
        self,
        first_day: str,
        last_day: str,
        vid: int = 0,
        cur: Any | None = None,
    ) -> dict[int, dict[str, Any]]: ...

    def get_maintenance_summary(
        self,
        first_day: str,
        last_day: str,
        vid: int = 0,
        cur: Any | None = None,
    ) -> dict[int, dict[str, Any]]: ...

    def get_equipment_usage(
        self,
        first_day: str,
        last_day: str,
        vid: int = 0,
        cur: Any | None = None,
    ) -> list[dict[str, Any]]: ...

    def get_print_vehicle_log(
        self,
        vehicle_id: int,
        first_day: str,
        last_day: str,
        cur: Any | None = None,
    ) -> tuple[list[dict[str, Any]], int]: ...


class TripRepositoryProtocol(Protocol):
    def add(
        self,
        vehicle_id: int | str | None,
        date_val: str,
        driver: str,
        odo_start: int | str | None,
        odo_end: int | str | None,
        purpose: str,
        notes: str,
        added_by: str,
        *,
        time_start: str | None = None,
        time_end: str | None = None,
        equipment_used: list[dict] | None = None,
        status: TripStatus = TripStatus.COMPLETED,
        client_mutation_id: str | None = None,
    ) -> int: ...

    def get_page(
        self,
        *,
        vehicle_id: str | int | None = None,
        okres: str = "",
        od: str = "",
        do_: str = "",
        page: int = 1,
    ) -> tuple[list[dict], int, int, int]: ...

    def get_by_id(self, trip_id: int | str) -> dict[str, Any] | None: ...

    def get_active_by_vehicle(self, vehicle_id: int | str) -> dict[str, Any] | None: ...

    def get_active_trips(self, vehicle_id: int | str | None = None) -> list[dict[str, Any]]: ...

    def get_by_client_mutation_id(self, mutation_id: str | None) -> dict[str, Any] | None: ...

    def finish(
        self,
        trip_id: int | str,
        odo_end: int | str | None,
        time_end: str | None,
        *,
        equipment_used: list[dict[str, Any]] | None = None,
        mutation_digest: str | None = None,
        notes: str | None = None,
    ) -> dict[str, Any] | None: ...

    def delete(
        self,
        trip_id: int | str,
        requester: str,
        *,
        is_admin: bool = False,
    ) -> None: ...


class VehicleRepositoryProtocol(Protocol):
    def get_all(self) -> list[dict]: ...

    def get_active(self, vehicle_id: str | int | None) -> dict[str, Any] | None: ...

    def get_by_id(self, vid: int) -> dict[str, Any] | None: ...

    def get_last_km(self, vid: int) -> tuple[int | None, str | None]: ...

    def get_recent_drivers(self, days: int = 90) -> list[str]: ...

    def add(self, name: str, plate: str, type_: str) -> None: ...

    def update(self, vid: int, name: str, plate: str, type_: str) -> None: ...

    def delete(self, vid: int) -> None: ...

    def has_linked_rows(self, vid: int) -> bool: ...


class CorrectionRepositoryProtocol(Protocol):
    def apply_trip_odo_correction(
        self,
        trip_id: int,
        new_odo_end: int,
        reason: str,
        actor: str,
        *,
        is_admin: bool = False,
    ) -> dict[str, Any]: ...


class EquipmentRepositoryProtocol(Protocol):
    def list(self, vehicle_id: int | str | None = None) -> list[dict[str, Any]]: ...

    def get_by_id(self, equipment_id: int | str) -> dict[str, Any] | None: ...

    def add(self, **fields: Any) -> int: ...

    def update(self, equipment_id: int | str, **fields: Any) -> None: ...

    def retire(self, equipment_id: int | str) -> None: ...

    def active_for_vehicle(self, vehicle_id: int | str) -> list[dict[str, Any]]: ...


class FuelRepositoryProtocol(Protocol):
    def add(
        self,
        vehicle_id: int | str | None,
        date_val: str,
        driver: str,
        odometer: int | str | None,
        liters: float | str | None,
        cost: float | str | None,
        notes: str,
        added_by: str,
    ) -> None: ...

    def import_receipt(self, cur: Any, tag: str, user_id: int | None, days: int) -> str | None: ...

    def find_import_receipt(self, tag: str, user_id: int | None, days: int) -> str | None: ...

    def locked_import_receipt(
        self, tag: str, user_id: int | None, key: str, days: int
    ) -> str | None: ...

    def add_many(
        self,
        entries: list[dict[str, Any]],
        *,
        audit: Callable[[Any], None] | None = None,
        guard: Callable[[Any], bool] | None = None,
    ) -> int: ...

    def get_by_id(self, entry_id: int | str) -> dict[str, Any] | None: ...

    def update(
        self,
        entry_id: int | str,
        vehicle_id: int | str | None,
        date_val: str,
        driver: str,
        odometer: int | str | None,
        liters: float | str | None,
        cost: float | str | None,
        notes: str,
    ) -> None: ...

    def delete(
        self,
        entry_id: int | str,
        requester: str,
        *,
        is_admin: bool = False,
    ) -> None: ...

    def get_page(
        self,
        *,
        vehicle_id: str | int | None = None,
        okres: str = "",
        od: str = "",
        do_: str = "",
        page: int = 1,
    ) -> tuple[list[dict], int, int, int]: ...


class MaintenanceRepositoryProtocol(Protocol):
    def add(
        self,
        vehicle_id: int | str | None,
        date_val: str,
        odometer: int | str | None,
        description: str,
        cost: float | str | None,
        notes: str,
        added_by: str,
        status: str,
        priority: str,
        due_date: str | None,
    ) -> None: ...

    def get_by_id(self, entry_id: int | str) -> dict[str, Any] | None: ...

    def update(
        self,
        entry_id: int | str,
        vehicle_id: int | str | None,
        date_val: str,
        odometer: int | str | None,
        description: str,
        cost: float | str | None,
        notes: str,
        status: str,
        priority: str,
        due_date: str | None,
    ) -> None: ...

    def delete(
        self,
        entry_id: int | str,
        requester: str,
        *,
        is_admin: bool = False,
    ) -> None: ...

    def get_page(
        self,
        *,
        vehicle_id: str | int | None = None,
        status_filter: str = "all",
        okres: str = "",
        od: str = "",
        do_: str = "",
        page: int = 1,
    ) -> tuple[list[dict], int, int, int]: ...

    def get_overdue_counts(self) -> dict[int, int]: ...

    def complete(self, entry_id: int | str) -> dict[str, Any] | None: ...

    def create_next(
        self, entry_id: int | str, added_by: str | None = None
    ) -> dict[str, Any] | None: ...
