from __future__ import annotations

from dataclasses import dataclass

from backend.domain.exceptions import ForbiddenError, NotFoundError, ValidationError
from backend.helpers import ensure_non_empty_text, parse_positive_int_field
from backend.infrastructure.repositories.protocols import CorrectionRepositoryProtocol


@dataclass(slots=True, frozen=True)
class CorrectTripCommand:
    trip_id: str
    new_odo_end: str | None
    reason: str
    added_by: str
    is_admin: bool = False


class CorrectTripUseCase:
    def __init__(self, correction_repo: CorrectionRepositoryProtocol):
        self._repo = correction_repo

    def execute_instance(self, cmd: CorrectTripCommand) -> dict:
        try:
            actor = ensure_non_empty_text(cmd.added_by, "Uzytkownik")
            reason = ensure_non_empty_text(cmd.reason, "Powod korekty")
        except ValueError as exc:
            raise ValidationError(str(exc)) from exc

        try:
            trip_id = int((cmd.trip_id or "").strip())
        except (TypeError, ValueError):
            raise ValidationError("Nieprawidlowy identyfikator wyjazdu.") from None
        if trip_id <= 0:
            raise ValidationError("Nieprawidlowy identyfikator wyjazdu.")

        new_odo_end = parse_positive_int_field(cmd.new_odo_end, "Km koniec")
        if new_odo_end is None:
            raise ValidationError("Km koniec jest wymagany.")

        try:
            return self._repo.apply_trip_odo_correction(
                trip_id=trip_id,
                new_odo_end=new_odo_end,
                reason=reason,
                actor=actor,
                is_admin=cmd.is_admin,
            )
        except (NotFoundError, ForbiddenError, ValidationError):
            raise
        except Exception as exc:
            raise ValidationError("Nie udalo sie wykonac korekty.") from exc

    @classmethod
    def execute(cls, cmd: CorrectTripCommand) -> dict:
        from backend.application import UseCaseFactory

        return UseCaseFactory.get_correct_trip_use_case().execute_instance(cmd)
