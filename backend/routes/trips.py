from __future__ import annotations

from datetime import date
from urllib.parse import urlsplit

from flask import Flask, abort, flash, redirect, render_template, request, session, url_for
from flask.typing import ResponseReturnValue
from psycopg2 import IntegrityError

from backend.application import (
    AddTripCommand,
    AddTripUseCase,
    GetTripsQuery,
    GetTripsUseCase,
    UseCaseFactory,
)
from backend.domain.exceptions import ForbiddenError, NotFoundError, ValidationError
from backend.helpers import (
    is_current_user_admin,
    login_required,
    parse_positive_int,
    parse_trip_equipment_form,
    validate_date_range,
)
from backend.services.audit_service import AuditService
from backend.services.cache_service import get_vehicles_cached


def _safe_redirect_target() -> str:
    """Return the referrer only when it stays on this origin, else the trips page."""
    referrer = request.referrer
    if referrer:
        try:
            target = urlsplit(referrer)
        except ValueError:
            # Malformed URL (e.g. an unbalanced "[" in the host): fall back safely.
            return url_for("trips")
        if target.netloc:
            if target.scheme in {"http", "https"} and target.netloc.lower() == request.host.lower():
                return referrer
        elif referrer.startswith("/") and not referrer.startswith("//") and "\\" not in referrer:
            return referrer
    return url_for("trips")


def register_routes(app: Flask) -> None:
    @app.route("/wyjazdy", methods=["GET", "POST"], endpoint="trips")
    @login_required
    def trips() -> ResponseReturnValue:
        vehicles = get_vehicles_cached()

        if request.method == "POST":
            f = request.form
            vehicle_id = f.get("vehicle_id", "").strip()
            if not vehicle_id:
                raise ValidationError("Wybierz pojazd.")

            # Resolve purpose — UI-specific select + custom field logic
            purpose_sel = f.get("purpose_select", "").strip()
            if purpose_sel == "__inne__":
                purpose = f.get("purpose_custom", "").strip()
            else:
                purpose = purpose_sel or f.get("purpose", "")

            try:
                equipment_used = parse_trip_equipment_form(request.form)
            except ValueError as exc:
                raise ValidationError(str(exc)) from exc

            cmd = AddTripCommand(
                vehicle_id=vehicle_id,
                date_val=f.get("date", ""),
                driver=f.get("driver", "").strip(),
                odo_start=f.get("odo_start") or None,
                odo_end=f.get("odo_end") or None,
                purpose=purpose,
                notes=f.get("notes", "").strip(),
                added_by=session["username"],
                time_start=f.get("time_start") or None,
                time_end=f.get("time_end") or None,
                equipment_used=equipment_used or None,
            )
            try:
                AddTripUseCase.execute(cmd)
            except IntegrityError:
                raise ValidationError(
                    "Nie udało się zapisać wyjazdu. Sprawdź dane i spróbuj ponownie."
                ) from None

            flash("Wyjazd zapisany.", "success")
            return redirect(
                url_for(
                    "trips",
                    vehicle_id=vehicle_id,
                    okres=request.args.get("okres", ""),
                    od=request.args.get("od", ""),
                    do=request.args.get("do", ""),
                    page=1,
                )
            )

        vid_raw = request.args.get("vehicle_id", "").strip()
        vid = ""
        if vid_raw:
            try:
                vid = str(int(vid_raw))
            except ValueError:
                abort(400, description="Nieprawidłowy identyfikator pojazdu.")
        okres = request.args.get("okres", "")
        try:
            od, do_ = validate_date_range(request.args.get("od"), request.args.get("do"))
        except ValueError as exc:
            abort(400, description=str(exc))
        page = parse_positive_int(request.args.get("page"), default=1)

        query = GetTripsQuery(
            vehicle_id=vid,
            okres=okres,
            od=od,
            do_=do_,
            page=page,
        )
        entries, total, total_pages, page = GetTripsUseCase.execute(query)

        add_open = request.args.get("add", "") == "1"
        return render_template(
            "trips.html",
            vehicles=vehicles,
            entries=entries,
            today=date.today().isoformat(),
            selected_vehicle=vid,
            okres=okres,
            od=od,
            do_=do_,
            page=page,
            total_pages=total_pages,
            total=total,
            add_open=add_open,
        )

    @app.route("/wyjazdy/<int:eid>/usun", methods=["POST"], endpoint="trip_delete")
    @login_required
    def trip_delete(eid: int) -> ResponseReturnValue:
        repo = UseCaseFactory.get_trip_repo()
        try:
            repo.delete(
                trip_id=eid,
                requester=session["username"],
                is_admin=is_current_user_admin(),
            )
            AuditService.log(
                "Usunięcie",
                "Wyjazd",
                f"ID: {eid}",
                username=session["username"],
            )
            flash("Wyjazd usunięty.", "success")
        except NotFoundError:
            flash("Nie znaleziono wyjazdu.", "error")
        except ForbiddenError:
            flash("Brak uprawnień do usunięcia wyjazdu.", "error")
        return redirect(_safe_redirect_target())
