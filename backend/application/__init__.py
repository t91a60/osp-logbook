"""
Application layer — Use Cases.

Use cases orchestrate:
  1. Input validation (via dataclass DTO)
  2. Repository calls (infrastructure layer)
  3. Side effects: audit logging, cache invalidation

Rules:
  - No Flask imports anywhere in this package.
  - No direct SQL / psycopg2 calls — use repositories.
  - Return plain dataclasses or dicts (no Flask Response objects).
"""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from backend.infrastructure.repositories.dashboard import DashboardRepository
    from backend.infrastructure.repositories.fuel import FuelRepository
    from backend.infrastructure.repositories.maintenance import MaintenanceRepository
    from backend.infrastructure.repositories.report import ReportRepository
    from backend.infrastructure.repositories.trips import TripRepository
    from backend.infrastructure.repositories.vehicles import VehicleRepository

# -- Corrections -------------------------------------------------------------
from .corrections import CorrectTripCommand, CorrectTripUseCase

# -- Dashboard ---------------------------------------------------------------
from .dashboard import DashboardResult, GetDashboardUseCase

# -- Fuel --------------------------------------------------------------------
from .fuel import (
    AddFuelCommand,
    AddFuelUseCase,
    DeleteFuelCommand,
    DeleteFuelUseCase,
    EditFuelCommand,
    EditFuelUseCase,
    GetFuelByIdUseCase,
    GetFuelQuery,
    GetFuelUseCase,
    ImportFuelCommand,
    ImportFuelOutcome,
    ImportFuelUseCase,
)

# -- Maintenance -------------------------------------------------------------
from .maintenance import (
    AddMaintenanceCommand,
    AddMaintenanceUseCase,
    CompleteMaintenanceCommand,
    CompleteMaintenanceUseCase,
    CreateNextMaintenanceCommand,
    CreateNextMaintenanceUseCase,
    DeleteMaintenanceCommand,
    DeleteMaintenanceUseCase,
    EditMaintenanceCommand,
    EditMaintenanceUseCase,
    GetMaintenanceByIdUseCase,
    GetMaintenanceQuery,
    GetMaintenanceUseCase,
)

# -- Report ------------------------------------------------------------------
from .report import GenerateReportUseCase, ReportQuery, ReportResult

# -- Trips -------------------------------------------------------------------
from .trips import (
    AddTripCommand,
    AddTripUseCase,
    FinishTripCommand,
    FinishTripUseCase,
    GetTripsQuery,
    GetTripsUseCase,
    StartTripCommand,
    StartTripUseCase,
)


class UseCaseFactory:
    """Jedyny kontener DI (Dependency Injection) tworzący instancje use case'ów.

    Zasady:
      - Tylko ta klasa tworzy instancje repozytoriów i use case'ów.
      - Trasy (routes) i testy mogą wywoływać `get_*_use_case()` lub
        przekazać własne mock-repo przy testowaniu.
      - Metody `get_*_repo()` są dostępne tylko dla zaawansowanych
        scenariuszy (np. admin route z wieloma repozytoriami).
    """

    # ── Repository factories ──────────────────────────────────────────────

    @staticmethod
    def get_dashboard_repo() -> DashboardRepository:
        from backend.infrastructure.repositories.dashboard import DashboardRepository

        return DashboardRepository()

    @staticmethod
    def get_report_repo() -> ReportRepository:
        from backend.infrastructure.repositories.report import ReportRepository

        return ReportRepository()

    @staticmethod
    def get_trip_repo() -> TripRepository:
        from backend.infrastructure.repositories.trips import TripRepository

        return TripRepository()

    @staticmethod
    def get_correction_repo():
        from backend.infrastructure.repositories.corrections import CorrectionRepository

        return CorrectionRepository()

    @staticmethod
    def get_equipment_repo():
        from backend.infrastructure.repositories.equipment import EquipmentRepository

        return EquipmentRepository()

    @staticmethod
    def get_vehicle_repo() -> VehicleRepository:
        from backend.infrastructure.repositories.vehicles import VehicleRepository

        return VehicleRepository()

    @staticmethod
    def get_fuel_repo() -> FuelRepository:
        from backend.infrastructure.repositories.fuel import FuelRepository

        return FuelRepository()

    @staticmethod
    def get_maintenance_repo() -> MaintenanceRepository:
        from backend.infrastructure.repositories.maintenance import MaintenanceRepository

        return MaintenanceRepository()

    # ── Dashboard use cases ───────────────────────────────────────────────

    @staticmethod
    def get_dashboard_use_case() -> GetDashboardUseCase:
        return GetDashboardUseCase(dashboard_repo=UseCaseFactory.get_dashboard_repo())

    # ── Trip use cases ────────────────────────────────────────────────────

    @staticmethod
    def get_add_trip_use_case() -> AddTripUseCase:
        return AddTripUseCase(
            trip_repo=UseCaseFactory.get_trip_repo(),
            vehicle_repo=UseCaseFactory.get_vehicle_repo(),
        )

    @staticmethod
    def get_trips_use_case() -> GetTripsUseCase:
        return GetTripsUseCase(trip_repo=UseCaseFactory.get_trip_repo())

    @staticmethod
    def get_finish_trip_use_case() -> FinishTripUseCase:
        return FinishTripUseCase(trip_repo=UseCaseFactory.get_trip_repo())

    @staticmethod
    def get_correct_trip_use_case() -> CorrectTripUseCase:
        return CorrectTripUseCase(correction_repo=UseCaseFactory.get_correction_repo())

    @staticmethod
    def get_start_trip_use_case() -> StartTripUseCase:
        return StartTripUseCase(
            trip_repo=UseCaseFactory.get_trip_repo(),
            vehicle_repo=UseCaseFactory.get_vehicle_repo(),
        )

    # ── Report use cases ──────────────────────────────────────────────────

    @staticmethod
    def get_generate_report_use_case() -> GenerateReportUseCase:
        return GenerateReportUseCase(report_repo=UseCaseFactory.get_report_repo())

    # ── Fuel use cases ────────────────────────────────────────────────────

    @staticmethod
    def get_add_fuel_use_case() -> AddFuelUseCase:
        return AddFuelUseCase(
            fuel_repo=UseCaseFactory.get_fuel_repo(),
            vehicle_repo=UseCaseFactory.get_vehicle_repo(),
        )

    @staticmethod
    def get_edit_fuel_use_case() -> EditFuelUseCase:
        return EditFuelUseCase(
            fuel_repo=UseCaseFactory.get_fuel_repo(),
            vehicle_repo=UseCaseFactory.get_vehicle_repo(),
        )

    @staticmethod
    def get_delete_fuel_use_case() -> DeleteFuelUseCase:
        return DeleteFuelUseCase(fuel_repo=UseCaseFactory.get_fuel_repo())

    @staticmethod
    def get_fuel_list_use_case() -> GetFuelUseCase:
        return GetFuelUseCase(fuel_repo=UseCaseFactory.get_fuel_repo())

    @staticmethod
    def get_fuel_by_id_use_case() -> GetFuelByIdUseCase:
        return GetFuelByIdUseCase(fuel_repo=UseCaseFactory.get_fuel_repo())

    @staticmethod
    def get_import_fuel_use_case() -> ImportFuelUseCase:
        return ImportFuelUseCase(
            fuel_repo=UseCaseFactory.get_fuel_repo(),
            vehicle_repo=UseCaseFactory.get_vehicle_repo(),
        )

    # ── Maintenance use cases ─────────────────────────────────────────────

    @staticmethod
    def get_add_maintenance_use_case() -> AddMaintenanceUseCase:
        return AddMaintenanceUseCase(
            maintenance_repo=UseCaseFactory.get_maintenance_repo(),
            vehicle_repo=UseCaseFactory.get_vehicle_repo(),
        )

    @staticmethod
    def get_edit_maintenance_use_case() -> EditMaintenanceUseCase:
        return EditMaintenanceUseCase(
            maintenance_repo=UseCaseFactory.get_maintenance_repo(),
            vehicle_repo=UseCaseFactory.get_vehicle_repo(),
        )

    @staticmethod
    def get_delete_maintenance_use_case() -> DeleteMaintenanceUseCase:
        return DeleteMaintenanceUseCase(maintenance_repo=UseCaseFactory.get_maintenance_repo())

    @staticmethod
    def get_maintenance_list_use_case() -> GetMaintenanceUseCase:
        return GetMaintenanceUseCase(maintenance_repo=UseCaseFactory.get_maintenance_repo())

    @staticmethod
    def get_maintenance_by_id_use_case() -> GetMaintenanceByIdUseCase:
        return GetMaintenanceByIdUseCase(maintenance_repo=UseCaseFactory.get_maintenance_repo())

    @staticmethod
    def get_complete_maintenance_use_case() -> CompleteMaintenanceUseCase:
        return CompleteMaintenanceUseCase(maintenance_repo=UseCaseFactory.get_maintenance_repo())

    @staticmethod
    def get_create_next_maintenance_use_case() -> CreateNextMaintenanceUseCase:
        return CreateNextMaintenanceUseCase(maintenance_repo=UseCaseFactory.get_maintenance_repo())


__all__ = [
    # Factory
    "UseCaseFactory",
    # Dashboard
    "GetDashboardUseCase",
    "DashboardResult",
    # Report
    "GenerateReportUseCase",
    "ReportQuery",
    "ReportResult",
    # Trips
    "AddTripUseCase",
    "AddTripCommand",
    "CorrectTripUseCase",
    "CorrectTripCommand",
    "GetTripsUseCase",
    "GetTripsQuery",
    "StartTripUseCase",
    "StartTripCommand",
    "FinishTripUseCase",
    "FinishTripCommand",
    # Fuel
    "AddFuelUseCase",
    "AddFuelCommand",
    "EditFuelUseCase",
    "EditFuelCommand",
    "DeleteFuelUseCase",
    "DeleteFuelCommand",
    "GetFuelUseCase",
    "GetFuelQuery",
    "GetFuelByIdUseCase",
    "ImportFuelUseCase",
    "ImportFuelCommand",
    "ImportFuelOutcome",
    # Maintenance
    "AddMaintenanceUseCase",
    "AddMaintenanceCommand",
    "EditMaintenanceUseCase",
    "EditMaintenanceCommand",
    "DeleteMaintenanceUseCase",
    "DeleteMaintenanceCommand",
    "GetMaintenanceUseCase",
    "GetMaintenanceQuery",
    "GetMaintenanceByIdUseCase",
    "CompleteMaintenanceUseCase",
    "CompleteMaintenanceCommand",
    "CreateNextMaintenanceUseCase",
    "CreateNextMaintenanceCommand",
]
