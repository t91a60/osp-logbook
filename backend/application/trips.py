"""
Trip use cases — add and paginate trip entries.

AddTripUseCase:
  Validates the input command, delegates to TripRepository, emits an audit
  log entry, and invalidates relevant caches.  Raises ValidationError on bad
  input so the caller (route or API) never needs to re-validate.

GetTripsUseCase:
  Thin wrapper around TripRepository.get_page() — exists mainly so routes
  can depend on a stable application-layer interface instead of the
  repository directly, making future changes (e.g. adding authorisation
  checks) transparent to callers.

No Flask imports anywhere in this module.
"""

from __future__ import annotations

import hashlib
import json
import uuid
from dataclasses import dataclass

from psycopg2 import IntegrityError

from backend.domain.exceptions import ForbiddenError, NotFoundError, ValidationError
from backend.domain.trips import TripStatus
from backend.helpers import (
    ensure_non_empty_text,
    parse_positive_int_field,
    validate_iso_date,
    validate_odometer_range,
)
from backend.infrastructure.repositories.base import _to_int
from backend.infrastructure.repositories.protocols import (
    TripRepositoryProtocol,
    VehicleRepositoryProtocol,
)
from backend.services.audit_service import AuditService


class _ExistingTrip(Exception):
    def __init__(self, trip_id: int):
        self.trip_id = trip_id


def _replayed_trip(existing: dict, actor: str) -> int:
    if existing.get("deleted_at") or existing.get("added_by") != actor:
        raise ValidationError("Identyfikator operacji jest już użyty.")
    return int(existing["id"])


# ---------------------------------------------------------------------------
# AddTripUseCase
# ---------------------------------------------------------------------------


@dataclass(slots=True, frozen=True)
class AddTripCommand:
    """Input DTO for AddTripUseCase.

    All values are accepted as raw strings (as they arrive from form/JSON)
    so that validation lives in the use case, not the route.

    Attributes:
        vehicle_id:      Raw vehicle ID string (e.g. "1").
        date_val:        Trip date in ``YYYY-MM-DD`` format.
        driver:          Driver name (non-empty).
        odo_start:       Odometer at start (optional, positive int as string).
        odo_end:         Odometer at end (optional, positive int as string).
        purpose:         Trip purpose / description (non-empty).
        notes:           Optional free-text notes.
        added_by:        Username of the submitter (from session).
        time_start:      Optional HH:MM string.
        time_end:        Optional HH:MM string.
        equipment_used:  List of equipment dicts from the form parser.
            client_mutation_id: Optional offline mutation UUID.
    """

    vehicle_id: str
    date_val: str
    driver: str
    odo_start: str | None
    odo_end: str | None
    purpose: str
    notes: str
    added_by: str
    time_start: str | None = None
    time_end: str | None = None
    equipment_used: list[dict] | None = None
    client_mutation_id: str | None = None


class AddTripUseCase:
    """Validate → persist → audit → invalidate cache.

    Usage::

        cmd = AddTripCommand(vehicle_id="1", date_val="2026-05-12", ...)
        trip_id = AddTripUseCase.execute(cmd)

    Raises:
        ValidationError: on any validation failure (bad date, missing field,
                         invalid vehicle, odometer range mismatch).
    """

    def __init__(self, trip_repo: TripRepositoryProtocol, vehicle_repo: VehicleRepositoryProtocol):
        self._trip_repo = trip_repo
        self._vehicle_repo = vehicle_repo

    def execute_instance(self, cmd: AddTripCommand) -> int:
        """Validate the command, write to DB, emit side-effects.

        Returns:
            The new trip's primary key (int).

        Raises:
            ValidationError: if any field fails validation.
        """
        mutation_id = (cmd.client_mutation_id or "").strip() or None
        if mutation_id:
            try:
                uuid.UUID(mutation_id)
            except ValueError:
                raise ValidationError("Nieprawidłowy identyfikator operacji.") from None
            existing = self._trip_repo.get_by_client_mutation_id(mutation_id)
            if existing:
                return _replayed_trip(existing, cmd.added_by)

        # ── 1. Validate fields ──────────────────────────────────────────
        try:
            trip_date = validate_iso_date(cmd.date_val, "Data", max_future_days=1)
            driver = ensure_non_empty_text(cmd.driver, "Kierowca")
            purpose = ensure_non_empty_text(cmd.purpose, "Cel wyjazdu")
        except ValueError as exc:
            raise ValidationError(str(exc)) from exc

        try:
            odo_start = parse_positive_int_field(cmd.odo_start, "Km start")
            odo_end = parse_positive_int_field(cmd.odo_end, "Km koniec")
        except ValueError as exc:
            raise ValidationError(str(exc)) from exc

        try:
            validate_odometer_range(odo_start, odo_end)
        except ValueError as exc:
            raise ValidationError(str(exc)) from exc

        # ── 2. Validate vehicle exists and is active ────────────────────
        vehicle = self._vehicle_repo.get_active(cmd.vehicle_id)
        if not vehicle:
            raise ValidationError("Nieprawidłowy pojazd.")

        # ── 3. Persist ──────────────────────────────────────────────────
        try:
            trip_id = self._trip_repo.add(
                vehicle_id=vehicle["id"],
                date_val=trip_date,
                driver=driver,
                odo_start=odo_start,
                odo_end=odo_end,
                purpose=purpose,
                notes=cmd.notes,
                added_by=cmd.added_by,
                time_start=cmd.time_start or None,
                time_end=cmd.time_end or None,
                equipment_used=cmd.equipment_used or None,
                client_mutation_id=mutation_id,
            )
        except IntegrityError:
            if mutation_id:
                existing = self._trip_repo.get_by_client_mutation_id(mutation_id)
                if existing:
                    return _replayed_trip(existing, cmd.added_by)
            raise

        # ── 4. Side effects (best-effort, non-fatal) ────────────────────
        AuditService.log(
            "Dodanie",
            "Wyjazd",
            f"Pojazd ID: {vehicle['id']}, Kierowca: {driver}, Data: {trip_date}",
            username=cmd.added_by,
        )
        return trip_id

    @classmethod
    def execute(cls, cmd: AddTripCommand) -> int:
        from backend.application import UseCaseFactory

        use_case = UseCaseFactory.get_add_trip_use_case()
        return use_case.execute_instance(cmd)


# ---------------------------------------------------------------------------
# StartTripUseCase
# ---------------------------------------------------------------------------


def _normalize_time_hhmm(value: str | None) -> str:
    text = (value or "").strip()
    if not text:
        raise ValueError("Godzina rozpoczęcia jest wymagana.")
    parts = text.split(":")
    if len(parts) != 2 or not all(part.isdigit() for part in parts):
        raise ValueError("Godzina rozpoczęcia musi mieć format HH:MM.")
    hour, minute = int(parts[0]), int(parts[1])
    if hour > 23 or minute > 59:
        raise ValueError("Godzina rozpoczęcia musi mieć format HH:MM.")
    return f"{hour:02d}:{minute:02d}"


@dataclass(slots=True, frozen=True)
class StartTripCommand:
    """Input DTO for StartTripUseCase.

    The start flow always creates one ACTIVE trip with a mandatory start
    odometer. Completion happens later on the same record (P0.3).
    """

    vehicle_id: str
    driver: str
    date_val: str
    time_start: str | None
    odo_start: str | None
    purpose: str
    added_by: str
    notes: str = ""
    client_mutation_id: str | None = None


class StartTripUseCase:
    """Validate and create exactly one ACTIVE trip for a vehicle."""

    def __init__(
        self,
        trip_repo: TripRepositoryProtocol,
        vehicle_repo: VehicleRepositoryProtocol,
    ):
        self._trip_repo = trip_repo
        self._vehicle_repo = vehicle_repo

    def _resolve_mutation_id(self, cmd: StartTripCommand) -> str | None:
        mutation_id = (cmd.client_mutation_id or "").strip() or None
        if not mutation_id:
            return None
        try:
            uuid.UUID(mutation_id)
        except ValueError:
            raise ValidationError("Nieprawidłowy identyfikator operacji.") from None
        existing = self._trip_repo.get_by_client_mutation_id(mutation_id)
        if existing:
            raise _ExistingTrip(_replayed_trip(existing, cmd.added_by.strip()))
        return mutation_id

    def execute_instance(self, cmd: StartTripCommand) -> int:
        try:
            mutation_id = self._resolve_mutation_id(cmd)
        except _ExistingTrip as exc:
            return exc.trip_id

        try:
            trip_date = validate_iso_date(cmd.date_val, "Data", max_future_days=1)
            driver = ensure_non_empty_text(cmd.driver, "Kierowca")
            purpose = ensure_non_empty_text(cmd.purpose, "Cel wyjazdu")
            actor = ensure_non_empty_text(cmd.added_by, "Użytkownik")
            time_start = _normalize_time_hhmm(cmd.time_start)
        except ValueError as exc:
            raise ValidationError(str(exc)) from exc

        odo_start = self._parse_odo_start(cmd.odo_start)

        vehicle = self._vehicle_repo.get_active(cmd.vehicle_id)
        if not vehicle:
            raise ValidationError("Nieprawidłowy pojazd.")

        if self._trip_repo.get_active_by_vehicle(vehicle["id"]):
            raise ValidationError(
                "Pojazd ma już aktywny wyjazd. Zakończ go przed rozpoczęciem nowego."
            )

        self._check_last_km(vehicle["id"], odo_start)

        try:
            trip_id = self._trip_repo.add(
                vehicle_id=vehicle["id"],
                date_val=trip_date,
                driver=driver,
                odo_start=odo_start,
                odo_end=None,
                purpose=purpose,
                notes=cmd.notes,
                added_by=actor,
                time_start=time_start,
                time_end=None,
                equipment_used=None,
                status=TripStatus.ACTIVE,
                client_mutation_id=mutation_id,
            )
        except IntegrityError as exc:
            if mutation_id:
                existing = self._trip_repo.get_by_client_mutation_id(mutation_id)
                if existing:
                    return _replayed_trip(existing, actor)
            raise ValidationError(
                "Pojazd ma już aktywny wyjazd. Zakończ go przed rozpoczęciem nowego."
            ) from exc

        AuditService.log(
            "Rozpoczęcie",
            "Wyjazd",
            f"Pojazd ID: {vehicle['id']}, Kierowca: {driver}, Data: {trip_date} {time_start}",
            username=actor,
        )
        return trip_id

    def _parse_odo_start(self, value):
        try:
            odo_start = parse_positive_int_field(value, "Km start")
        except ValueError as exc:
            raise ValidationError(str(exc)) from exc
        if odo_start is None:
            raise ValidationError("Km start jest wymagany.")
        return odo_start

    def _check_last_km(self, vehicle_id, odo_start):
        last_km, _last_date = self._vehicle_repo.get_last_km(vehicle_id)
        if last_km is not None and odo_start < last_km:
            raise ValidationError(
                f"Km start ({odo_start}) jest mniejszy niż ostatni znany licznik ({last_km})."
            )

    @classmethod
    def execute(cls, cmd: StartTripCommand) -> int:
        from backend.application import UseCaseFactory

        return UseCaseFactory.get_start_trip_use_case().execute_instance(cmd)


# ---------------------------------------------------------------------------
# FinishTripUseCase
# ---------------------------------------------------------------------------


@dataclass(slots=True, frozen=True)
class FinishTripCommand:
    """Input DTO for FinishTripUseCase.

    Finishing updates the same ACTIVE record created by StartTripUseCase.
    It never creates a second trip entry.
    """

    trip_id: str
    odo_end: str | None
    time_end: str | None
    added_by: str
    client_mutation_id: str | None = None
    equipment_used: list[dict] | None = None
    notes: str | None = None
    is_admin: bool = False


class FinishTripUseCase:
    """Validate and finish one ACTIVE trip on its original record."""

    def __init__(self, trip_repo: TripRepositoryProtocol):
        self._trip_repo = trip_repo

    def _parse_trip_id(self, value):
        try:
            trip_id = int((value or "").strip())
        except (TypeError, ValueError):
            raise ValidationError("Nieprawidłowy identyfikator wyjazdu.") from None
        if trip_id <= 0:
            raise ValidationError("Nieprawidłowy identyfikator wyjazdu.")
        return trip_id

    def _parse_odo_end(self, value):
        try:
            odo_end = parse_positive_int_field(value, "Km koniec")
        except ValueError as exc:
            raise ValidationError(str(exc)) from exc
        if odo_end is None:
            raise ValidationError("Km koniec jest wymagany.")
        return odo_end

    def _idempotent_result(self, trip, trip_id, odo_end, time_end, digest, equipment):
        if digest and digest == trip.get("finish_mutation_digest"):
            return trip_id
        if (
            not digest
            and not equipment
            and not trip.get("finish_mutation_digest")
            and _to_int(trip.get("odo_end")) == odo_end
            and str(trip.get("time_end") or "") == time_end
        ):
            return trip_id
        raise ValidationError("Wyjazd jest już zakończony.")

    def _handle_race(self, trip_id, odo_end, time_end, digest, equipment):
        refreshed = self._trip_repo.get_by_id(trip_id)
        if refreshed and str(refreshed.get("status") or "") == TripStatus.COMPLETED.value:
            return self._idempotent_result(
                refreshed,
                trip_id,
                odo_end,
                time_end,
                digest,
                equipment,
            )
        raise ValidationError("Nie udało się zakończyć wyjazdu. Spróbuj ponownie.")

    def execute_instance(self, cmd: FinishTripCommand) -> int:
        try:
            actor = ensure_non_empty_text(cmd.added_by, "Użytkownik")
        except ValueError as exc:
            raise ValidationError(str(exc)) from exc

        trip_id = self._parse_trip_id(cmd.trip_id)

        odo_end = self._parse_odo_end(cmd.odo_end)

        try:
            time_end = _normalize_time_hhmm(cmd.time_end)
        except ValueError as exc:
            raise ValidationError(str(exc)) from exc

        digest = None
        notes = (cmd.notes or "").strip() or None
        if cmd.client_mutation_id:
            try:
                mutation_id = str(uuid.UUID(cmd.client_mutation_id))
            except ValueError:
                raise ValidationError("Nieprawidłowy identyfikator operacji.") from None
            serialized = json.dumps(
                [mutation_id, actor, trip_id, odo_end, time_end, cmd.equipment_used or [], notes],
                sort_keys=True,
            )
            digest = hashlib.sha256(serialized.encode()).hexdigest()

        trip = self._trip_repo.get_by_id(trip_id)
        if not trip:
            raise NotFoundError("Nie znaleziono wyjazdu.")

        status = str(trip.get("status") or "")
        if status == TripStatus.COMPLETED.value:
            # Idempotent replay first: an already-applied finish (e.g. lost
            # reply) must be acknowledged even if the actor no longer owns the
            # record or lost admin rights since.
            return self._idempotent_result(
                trip,
                trip_id,
                odo_end,
                time_end,
                digest,
                cmd.equipment_used,
            )

        # Spójnie z usuwaniem wyjazdu: tylko autor wpisu lub administrator.
        # (Pusty added_by = wpis legacy, nie blokujemy.)
        owner = trip.get("added_by")
        if owner and not cmd.is_admin and owner != actor:
            raise ForbiddenError("Brak uprawnień do zakończenia wyjazdu.")

        if status != TripStatus.ACTIVE.value:
            raise ValidationError("Wyjazd nie jest aktywny.")

        odo_start = _to_int(trip.get("odo_start"))
        if odo_start is not None and odo_end < odo_start:
            raise ValidationError(
                f"Km koniec ({odo_end}) jest mniejszy niż km start ({odo_start})."
            )

        if digest or notes:
            row = self._trip_repo.finish(
                trip_id,
                odo_end,
                time_end,
                equipment_used=cmd.equipment_used,
                mutation_digest=digest,
                notes=notes,
            )
        elif cmd.equipment_used:
            row = self._trip_repo.finish(
                trip_id,
                odo_end,
                time_end,
                equipment_used=cmd.equipment_used,
            )
        else:
            row = self._trip_repo.finish(trip_id, odo_end, time_end)
        if row is None:
            return self._handle_race(trip_id, odo_end, time_end, digest, cmd.equipment_used)

        AuditService.log(
            "Zakończenie",
            "Wyjazd",
            f"ID: {trip_id}, Km koniec: {odo_end}, Godzina: {time_end}",
            username=actor,
        )
        return trip_id

    @classmethod
    def execute(cls, cmd: FinishTripCommand) -> int:
        from backend.application import UseCaseFactory

        return UseCaseFactory.get_finish_trip_use_case().execute_instance(cmd)


# ---------------------------------------------------------------------------
# GetTripsUseCase
# ---------------------------------------------------------------------------


@dataclass(slots=True, frozen=True)
class GetTripsQuery:
    """Input DTO for GetTripsUseCase.

    All fields are optional; omitting them returns an unfiltered, first-page
    result set.
    """

    vehicle_id: str | int | None = None
    okres: str = ""
    od: str = ""
    do_: str = ""
    page: int = 1


class GetTripsUseCase:
    """Paginate trip entries for the list view.

    Usage::

        q = GetTripsQuery(vehicle_id="1", page=2)
        entries, total, total_pages, page = GetTripsUseCase.execute(q)
    """

    def __init__(self, trip_repo: TripRepositoryProtocol):
        self._trip_repo = trip_repo

    def execute_instance(
        self,
        query: GetTripsQuery,
    ) -> tuple[list[dict], int, int, int]:
        """Return paginated trip rows.

        Returns:
            Tuple of ``(entries, total_count, total_pages, current_page)``
            matching the signature of ``TripRepository.get_page``.
        """
        return self._trip_repo.get_page(
            vehicle_id=query.vehicle_id,
            okres=query.okres,
            od=query.od,
            do_=query.do_,
            page=query.page,
        )

    @classmethod
    def execute(
        cls,
        query: GetTripsQuery,
    ) -> tuple[list[dict], int, int, int]:
        from backend.application import UseCaseFactory

        use_case = UseCaseFactory.get_trips_use_case()
        return use_case.execute_instance(query)
