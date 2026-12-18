"""
Fuel use cases — add, edit, delete, paginate and fetch fuel entries.

AddFuelUseCase     – validates input, delegates to FuelRepository, emits audit log.
EditFuelUseCase    – validates, finds vehicle, updates record, emits audit log.
DeleteFuelUseCase  – permission check, delete, emit audit log.
GetFuelUseCase     – thin pagination wrapper around FuelRepository.get_page().
GetFuelByIdUseCase – fetch a single fuel entry by PK.

No Flask imports anywhere in this module.
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from datetime import date
from typing import Any

from backend.domain.exceptions import ForbiddenError, NotFoundError, ValidationError
from backend.helpers import (
    ensure_non_empty_text,
    parse_positive_int_field,
    validate_iso_date,
)
from backend.infrastructure.repositories.protocols import (
    FuelRepositoryProtocol,
    VehicleRepositoryProtocol,
)
from backend.services.audit_service import AuditService
from backend.services.cache_service import invalidate_prefix, invalidate_tags

logger = logging.getLogger(__name__)


def _validate_fuel_fields(
    date_val: str,
    driver: str,
    liters: str | float | None,
    cost: str | float | None,
    odometer: str | int | None,
) -> tuple[str, str, float, float | None, int | None]:
    """Shared field validation for single and batch fuel writes."""
    try:
        fuel_date = validate_iso_date(date_val, "Data")
        driver_text = ensure_non_empty_text(driver, "Kierowca")
    except ValueError as exc:
        raise ValidationError(str(exc)) from exc

    try:
        liters_value = _to_float_field(liters, "Litry")
    except ValueError as exc:
        raise ValidationError(str(exc)) from exc
    if liters_value is None:
        raise ValidationError("Podaj ilość paliwa.")

    try:
        cost_value = _to_float_field(cost, "Koszt")
        odometer_value = parse_positive_int_field(odometer, "Stan km")
    except ValueError as exc:
        raise ValidationError(str(exc)) from exc

    return fuel_date, driver_text, liters_value, cost_value, odometer_value


# ---------------------------------------------------------------------------
# AddFuelUseCase
# ---------------------------------------------------------------------------


@dataclass(slots=True, frozen=True)
class AddFuelCommand:
    """Input DTO for AddFuelUseCase.

    All values are accepted as raw strings (as they arrive from form/JSON)
    so that validation lives in the use case, not the route.
    """

    vehicle_id: str | int
    date_val: str
    driver: str
    odometer: str | None
    liters: str | float | None
    cost: str | float | None
    notes: str
    added_by: str


class AddFuelUseCase:
    """Validate → persist → audit fuel entry.

    Usage (new-style)::

        cmd = AddFuelCommand(vehicle_id="1", date_val="2026-05-12", ...)
        use_case = UseCaseFactory.get_add_fuel_use_case()
        use_case.execute_instance(cmd)

    Usage (legacy classmethod)::

        AddFuelUseCase.execute(cmd)
    """

    def __init__(
        self,
        fuel_repo: FuelRepositoryProtocol,
        vehicle_repo: VehicleRepositoryProtocol,
    ) -> None:
        self._fuel_repo = fuel_repo
        self._vehicle_repo = vehicle_repo

    def execute_instance(self, cmd: AddFuelCommand) -> None:
        # ── 1. Validate fields ─────────────────────────────────────────
        fuel_date, driver, liters, cost, odometer = _validate_fuel_fields(
            cmd.date_val, cmd.driver, cmd.liters, cmd.cost, cmd.odometer
        )

        # ── 2. Validate vehicle ────────────────────────────────────────
        vehicle = self._vehicle_repo.get_active(cmd.vehicle_id)
        if not vehicle:
            raise ValidationError("Nieprawidłowy pojazd.")

        # ── 3. Persist ─────────────────────────────────────────────────
        self._fuel_repo.add(
            vehicle_id=vehicle["id"],
            date_val=fuel_date,
            driver=driver,
            odometer=odometer,
            liters=liters,
            cost=cost,
            notes=cmd.notes,
            added_by=cmd.added_by,
        )

        # ── 4. Side effects ────────────────────────────────────────────
        AuditService.log(
            "Dodanie",
            "Tankowanie",
            f"Pojazd ID: {vehicle['id']}, Litry: {liters}, Data: {fuel_date}",
            username=cmd.added_by,
        )

    @classmethod
    def execute(cls, cmd: AddFuelCommand) -> None:
        from backend.application import UseCaseFactory

        use_case = UseCaseFactory.get_add_fuel_use_case()
        return use_case.execute_instance(cmd)


# ---------------------------------------------------------------------------
# ImportFuelUseCase
# ---------------------------------------------------------------------------


@dataclass(slots=True, frozen=True)
class ImportFuelCommand:
    """Rows from a CSV import plus the importing user."""

    rows: list[dict[str, str]]
    added_by: str
    # Client-chosen key for one selected file. A repeat with the same key and
    # account (user_id, not the reusable username) within IMPORT_KEY_WINDOW_DAYS
    # returns the original result instead of inserting the rows again (safe
    # retry after a lost response). A key requires user_id.
    import_key: str | None = None
    user_id: int | None = None


@dataclass(slots=True, frozen=True)
class ImportFuelOutcome:
    imported: int
    skipped: int
    replayed: bool = False
    # False when a keyed batch wrote nothing and no receipt exists: the result
    # describes this request only, not a settled outcome for the key.
    final: bool = True


IMPORT_KEY_WINDOW_DAYS = 7
IMPORT_KEY_PATTERN = re.compile(r"[A-Za-z0-9-]{8,64}")
_IMPORT_SUMMARY = re.compile(r"Import CSV: (\d+) wpisów, pominięto (\d+)\.")


def _receipt_counts(details: str) -> tuple[int, int]:
    """(imported, skipped) as recorded in an import audit entry."""
    match = _IMPORT_SUMMARY.search(details)
    return (int(match.group(1)), int(match.group(2))) if match else (0, 0)


class ImportFuelUseCase:
    """Validate CSV rows, then persist the accepted ones in one transaction."""

    def __init__(
        self,
        fuel_repo: FuelRepositoryProtocol,
        vehicle_repo: VehicleRepositoryProtocol,
    ) -> None:
        self._fuel_repo = fuel_repo
        self._vehicle_repo = vehicle_repo

    def execute_instance(self, cmd: ImportFuelCommand) -> tuple[int, int]:
        """Return (imported, skipped)."""
        outcome = self.run(cmd)
        return outcome.imported, outcome.skipped

    def run(self, cmd: ImportFuelCommand) -> ImportFuelOutcome:
        """Import the batch; a replayed import key returns the stored result."""
        key = cmd.import_key

        def replay(imported: int, skipped: int) -> ImportFuelOutcome:
            # The original request may have committed and then failed before it
            # invalidated the dashboard caches; a replay clears them too.
            try:
                invalidate_prefix("dashboard:")
                invalidate_tags(["dashboard"])
            except Exception:
                logger.warning("CSV import: cache invalidation after replay failed", exc_info=True)
            return ImportFuelOutcome(imported, skipped, replayed=True)

        if key is not None and not IMPORT_KEY_PATTERN.fullmatch(key):
            raise ValidationError("Nieprawidłowy klucz importu.")
        if key and cmd.user_id is None:
            raise ValidationError("Klucz importu wymaga zalogowanego konta.")
        tag = f"[klucz:{key}] " if key else ""

        # A committed receipt wins over today's validation: the vehicles may have
        # been deactivated since, and the retry must still report the original
        # outcome. (A batch with zero valid rows commits nothing, so it leaves no
        # receipt and a corrected retry under the same key is allowed.)
        if key:
            details = self._fuel_repo.find_import_receipt(tag, cmd.user_id, IMPORT_KEY_WINDOW_DAYS)
            if details is not None:
                imported, skipped = _receipt_counts(details)
                return replay(imported, skipped)

        prepared: list[dict] = []
        errors = 0
        vehicles: dict[int, dict | None] = {}

        for line_no, row in enumerate(cmd.rows, start=2):
            try:
                vehicle_id = int(row.get("vehicle_id") or 0)
            except (TypeError, ValueError):
                vehicle_id = 0
            if vehicle_id <= 0:
                errors += 1
                logger.warning("Import CSV: wiersz %d — nieprawidłowy pojazd.", line_no)
                continue

            try:
                fuel_date, driver, liters, cost, odometer = _validate_fuel_fields(
                    (row.get("date") or "").strip() or date.today().isoformat(),
                    row.get("driver") or cmd.added_by,
                    row.get("liters"),
                    row.get("cost") or None,
                    None,
                )
            except ValidationError as exc:
                errors += 1
                logger.warning("Import CSV: pominięto wiersz %d: %s", line_no, exc)
                continue
            if liters <= 0:
                errors += 1
                logger.warning("Import CSV: wiersz %d — litry muszą być > 0.", line_no)
                continue
            if cost is not None and cost < 0:
                errors += 1
                logger.warning("Import CSV: wiersz %d — koszt nie może być ujemny.", line_no)
                continue

            if vehicle_id not in vehicles:
                vehicles[vehicle_id] = self._vehicle_repo.get_active(vehicle_id)
            vehicle = vehicles[vehicle_id]
            if not vehicle:
                errors += 1
                logger.warning(
                    "Import CSV: wiersz %d — pojazd %d nie istnieje.", line_no, vehicle_id
                )
                continue

            prepared.append(
                {
                    "vehicle_id": vehicle["id"],
                    "date_val": fuel_date,
                    "driver": driver,
                    "odometer": odometer,
                    "liters": liters,
                    "cost": cost,
                    "notes": row.get("notes") or "",
                    "added_by": cmd.added_by,
                }
            )

        # One audit entry per import that still records every accepted row, so
        # the log answers which vehicles, dates and liters were written. The
        # repository writes it in the same transaction as the batch: no import
        # can commit without its audit entry, and an audit failure rolls the
        # batch back instead of leaving unlogged rows behind.
        recorded = "; ".join(
            f"Pojazd ID: {row['vehicle_id']}, Litry: {row['liters']}, Data: {row['date_val']}"
            for row in prepared
        )

        def _audit_import(cur: Any) -> None:
            AuditService.log(
                "Import",
                "Tankowanie",
                f"{tag}Import CSV: {len(prepared)} wpisów, pominięto {errors}. {recorded}",
                username=cmd.added_by,
                user_id=cmd.user_id,
                cur=cur,
            )

        replayed: list[tuple[int, int]] = []

        def _guard(cur: Any) -> bool:
            # Serialize concurrent requests with the same key, then look for an
            # import that already committed under it (its audit entry is written
            # in the same transaction as the rows, so it is the proof).
            # Scoped like the receipt: same account and same key, nobody else.
            cur.execute(
                "SELECT pg_advisory_xact_lock(hashtext(%s))",
                (f"fuel-import:{cmd.user_id}:{key}",),
            )
            details = self._fuel_repo.import_receipt(cur, tag, cmd.user_id, IMPORT_KEY_WINDOW_DAYS)
            if details is None:
                return False
            replayed.append(_receipt_counts(details))
            return True

        if not prepared:
            if key:
                # A concurrent request with the same key may have committed
                # while this one found no eligible rows. Look again under the
                # same lock before reporting that nothing was written.
                details = self._fuel_repo.locked_import_receipt(
                    tag, cmd.user_id, key, IMPORT_KEY_WINDOW_DAYS
                )
                if details is not None:
                    imported, skipped = _receipt_counts(details)
                    return replay(imported, skipped)
                return ImportFuelOutcome(0, errors, final=False)
            # Nothing written: not an "imported" result either.
            return ImportFuelOutcome(0, errors, final=False)
        inserted = self._fuel_repo.add_many(
            prepared, audit=_audit_import, guard=_guard if key else None
        )
        if replayed:
            return replay(replayed[0][0], replayed[0][1])
        return ImportFuelOutcome(inserted, errors)

    @classmethod
    def execute(cls, cmd: ImportFuelCommand) -> tuple[int, int]:
        from backend.application import UseCaseFactory

        return UseCaseFactory.get_import_fuel_use_case().execute_instance(cmd)

    @classmethod
    def execute_outcome(cls, cmd: ImportFuelCommand) -> ImportFuelOutcome:
        from backend.application import UseCaseFactory

        return UseCaseFactory.get_import_fuel_use_case().run(cmd)


# ---------------------------------------------------------------------------
# EditFuelUseCase
# ---------------------------------------------------------------------------


@dataclass(slots=True, frozen=True)
class EditFuelCommand:
    """Input DTO for EditFuelUseCase."""

    entry_id: int
    vehicle_id: str
    date_val: str
    driver: str
    odometer: str | None
    liters: str | None
    cost: str | None
    notes: str
    requester: str
    is_admin: bool = False


class EditFuelUseCase:
    """Validate → update fuel entry → audit."""

    def __init__(
        self,
        fuel_repo: FuelRepositoryProtocol,
        vehicle_repo: VehicleRepositoryProtocol,
    ) -> None:
        self._fuel_repo = fuel_repo
        self._vehicle_repo = vehicle_repo

    def execute_instance(self, cmd: EditFuelCommand) -> None:
        # ── 1. Existence & ownership check ────────────────────────────
        entry = self._fuel_repo.get_by_id(cmd.entry_id)
        if not entry:
            raise NotFoundError("Nie znaleziono wpisu tankowania.")
        if not cmd.is_admin and entry.get("added_by") != cmd.requester:
            raise ForbiddenError("Brak uprawnień do edycji wpisu tankowania.")

        # ── 2. Validate fields ─────────────────────────────────────────
        try:
            fuel_date = validate_iso_date(cmd.date_val, "Data")
            driver = ensure_non_empty_text(cmd.driver, "Kierowca")
        except ValueError as exc:
            raise ValidationError(str(exc)) from exc

        try:
            liters = _to_float_field(cmd.liters, "Litry")
        except ValueError as exc:
            raise ValidationError(str(exc)) from exc
        if liters is None:
            raise ValidationError("Podaj ilość paliwa.")
        # Same rule as new entries and the DB check (liters > 0); any positive
        # value is allowed, however small.
        if not liters > 0:
            raise ValidationError("Litry muszą być większe od zera.")

        try:
            cost = _to_float_field(cmd.cost, "Koszt")
            odometer = parse_positive_int_field(cmd.odometer, "Stan km")
        except ValueError as exc:
            raise ValidationError(str(exc)) from exc

        # ── 3. Validate vehicle ────────────────────────────────────────
        vehicle = self._vehicle_repo.get_active(cmd.vehicle_id)
        if not vehicle:
            raise ValidationError("Nieprawidłowy pojazd.")

        # ── 4. Persist ─────────────────────────────────────────────────
        self._fuel_repo.update(
            entry_id=cmd.entry_id,
            vehicle_id=vehicle["id"],
            date_val=fuel_date,
            driver=driver,
            odometer=odometer,
            liters=liters,
            cost=cost,
            notes=cmd.notes,
        )

        AuditService.log(
            "Edycja",
            "Tankowanie",
            f"ID: {cmd.entry_id}, Pojazd: {vehicle['id']}, Data: {fuel_date}",
            username=cmd.requester,
        )

    @classmethod
    def execute(cls, cmd: EditFuelCommand) -> None:
        from backend.application import UseCaseFactory

        use_case = UseCaseFactory.get_edit_fuel_use_case()
        return use_case.execute_instance(cmd)


# ---------------------------------------------------------------------------
# DeleteFuelUseCase
# ---------------------------------------------------------------------------


@dataclass(slots=True, frozen=True)
class DeleteFuelCommand:
    """Input DTO for DeleteFuelUseCase."""

    entry_id: int
    requester: str
    is_admin: bool = False


class DeleteFuelUseCase:
    """Delete a fuel entry with permission guard → audit."""

    def __init__(self, fuel_repo: FuelRepositoryProtocol) -> None:
        self._fuel_repo = fuel_repo

    def execute_instance(self, cmd: DeleteFuelCommand) -> None:
        self._fuel_repo.delete(
            cmd.entry_id,
            requester=cmd.requester,
            is_admin=cmd.is_admin,
        )
        AuditService.log("Usunięcie", "Tankowanie", f"ID: {cmd.entry_id}", username=cmd.requester)

    @classmethod
    def execute(cls, cmd: DeleteFuelCommand) -> None:
        from backend.application import UseCaseFactory

        use_case = UseCaseFactory.get_delete_fuel_use_case()
        return use_case.execute_instance(cmd)


# ---------------------------------------------------------------------------
# GetFuelUseCase
# ---------------------------------------------------------------------------


@dataclass(slots=True, frozen=True)
class GetFuelQuery:
    """Input DTO for GetFuelUseCase."""

    vehicle_id: str | int | None = None
    okres: str = ""
    od: str = ""
    do_: str = ""
    page: int = 1


class GetFuelUseCase:
    """Paginate fuel entries for the list view."""

    def __init__(self, fuel_repo: FuelRepositoryProtocol) -> None:
        self._fuel_repo = fuel_repo

    def execute_instance(
        self,
        query: GetFuelQuery,
    ) -> tuple[list[dict], int, int, int]:
        return self._fuel_repo.get_page(
            vehicle_id=query.vehicle_id,
            okres=query.okres,
            od=query.od,
            do_=query.do_,
            page=query.page,
        )

    @classmethod
    def execute(
        cls,
        query: GetFuelQuery,
    ) -> tuple[list[dict], int, int, int]:
        from backend.application import UseCaseFactory

        use_case = UseCaseFactory.get_fuel_list_use_case()
        return use_case.execute_instance(query)


# ---------------------------------------------------------------------------
# GetFuelByIdUseCase
# ---------------------------------------------------------------------------


class GetFuelByIdUseCase:
    """Fetch a single fuel entry by its primary key."""

    def __init__(self, fuel_repo: FuelRepositoryProtocol) -> None:
        self._fuel_repo = fuel_repo

    def execute_instance(self, entry_id: int) -> dict | None:
        return self._fuel_repo.get_by_id(entry_id)

    @classmethod
    def execute(cls, entry_id: int) -> dict | None:
        from backend.application import UseCaseFactory

        use_case = UseCaseFactory.get_fuel_by_id_use_case()
        return use_case.execute_instance(entry_id)


# ---------------------------------------------------------------------------
# Internal helpers (no external I/O)
# ---------------------------------------------------------------------------


def _to_float_field(value: str | float | None, field_name: str) -> float | None:
    """Parse optional float form field; raises ValueError with field name on bad input."""
    if value in (None, ""):
        return None
    try:
        return float(str(value).replace(",", "."))
    except ValueError:
        raise ValueError(f"{field_name}: nieprawidłowa wartość liczbowa.") from None
