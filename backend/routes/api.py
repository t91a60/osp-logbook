from __future__ import annotations

import csv
import io
from contextlib import suppress
from datetime import date

from flask import Flask, Response, current_app, jsonify, request, session
from flask.typing import ResponseReturnValue

from backend.application import (
    AddFuelCommand,
    AddFuelUseCase,
    AddMaintenanceCommand,
    AddMaintenanceUseCase,
    AddTripCommand,
    AddTripUseCase,
    FinishTripCommand,
    FinishTripUseCase,
    ImportFuelCommand,
    ImportFuelUseCase,
    StartTripCommand,
    StartTripUseCase,
    UseCaseFactory,
)
from backend.application.fuel import IMPORT_KEY_PATTERN
from backend.domain.exceptions import DomainError
from backend.helpers import (
    format_size,
    is_current_user_admin,
    login_required,
    normalize_iso_date,
    parse_trip_equipment_form,
)
from backend.infrastructure.repositories.search import public_row, search_all
from backend.services.cache_service import get_or_set

# Limity importu CSV: chronią pamięć procesu i czas przetwarzania żądania.
MAX_CSV_BYTES = 5 * 1024 * 1024
MAX_CSV_ROWS = 5000
# Reserve for multipart framing (boundaries, headers, the CSRF field) when the
# whole request is capped by MAX_CONTENT_LENGTH.
MULTIPART_OVERHEAD_BYTES = 16 * 1024


def csv_upload_limit_bytes() -> int:
    """Largest CSV the importer accepts, never above what Flask lets through."""
    cap = current_app.config.get("MAX_CONTENT_LENGTH")
    if cap:
        cap = int(cap)
        # The fixed reserve is meant for the production cap. For a small cap it
        # would eat most of the space, so it shrinks with the cap; Flask's own
        # MAX_CONTENT_LENGTH still rejects an oversized whole request.
        reserve = min(MULTIPART_OVERHEAD_BYTES, cap // 8)
        return max(1, min(MAX_CSV_BYTES, cap - reserve))
    return MAX_CSV_BYTES


def _json_error(message: str, status_code: int) -> tuple[Response, int]:
    return jsonify({"success": False, "message": message}), status_code


def register_routes(app: Flask) -> None:
    from app import get_limiter

    limiter = get_limiter()

    @app.route("/api/openapi.json", endpoint="api_openapi")
    def api_openapi() -> ResponseReturnValue:
        from backend.openapi import build_openapi

        return jsonify(build_openapi())

    # ── Read-only API: last odometer reading ──────────────────────────────

    @app.route("/api/vehicle/<int:vid>/last_km", endpoint="api_vehicle_last_km")
    @login_required
    @limiter.limit("30 per minute")
    def api_vehicle_last_km(vid: int) -> ResponseReturnValue:
        cache_key = f"api:last_km:{vid}"
        vehicle_repo = UseCaseFactory.get_vehicle_repo()
        km, dt = get_or_set(
            cache_key,
            ttl_seconds=30,
            loader=lambda: vehicle_repo.get_last_km(vid),
        )

        days_ago = None
        iso = normalize_iso_date(dt) if dt else None
        if iso:
            with suppress(TypeError, ValueError):
                days_ago = (date.today() - date.fromisoformat(iso)).days

        return jsonify({"km": km, "date": dt, "days_ago": days_ago})

    # ── Read-only API: recent drivers ─────────────────────────────────────

    @app.route("/api/drivers", endpoint="api_drivers")
    @login_required
    @limiter.limit("30 per minute")
    def api_drivers() -> ResponseReturnValue:
        vehicle_repo = UseCaseFactory.get_vehicle_repo()
        drivers = get_or_set(
            "api:drivers:90d",
            ttl_seconds=300,
            loader=lambda: vehicle_repo.get_recent_drivers(days=90),
        )
        return jsonify(drivers)

    # ── Write API: add trip ───────────────────────────────────────────────

    @app.route("/api/trips", methods=["POST"], endpoint="api_add_trip")
    @login_required
    @limiter.limit("30 per minute")
    def api_add_trip() -> ResponseReturnValue:
        f = request.form

        # Resolve purpose — UI-specific select + custom field logic
        purpose_sel = f.get("purpose_select", "").strip()
        if purpose_sel == "__inne__":
            purpose = f.get("purpose_custom", "").strip()
        else:
            purpose = purpose_sel or f.get("purpose", "")

        odo_end = f.get("odo_end") or None
        time_end = f.get("time_end") or None

        # A fully completed form creates a COMPLETED trip in one record.
        # A quick form with only the start fields creates an ACTIVE trip.
        if f.get("trip_mode") == "completed" or odo_end or time_end:
            if not f.get("odo_start") or not odo_end:
                return _json_error("Podaj licznik początkowy i końcowy wyjazdu.", 400)
            try:
                equipment_used = parse_trip_equipment_form(request.form)
            except ValueError as exc:
                return _json_error(str(exc), 400)
            cmd = AddTripCommand(
                vehicle_id=f.get("vehicle_id", ""),
                date_val=f.get("date", ""),
                driver=f.get("driver", "").strip(),
                odo_start=f.get("odo_start") or None,
                odo_end=odo_end,
                purpose=purpose,
                notes=f.get("notes", "").strip(),
                added_by=session["username"],
                time_start=f.get("time_start") or None,
                time_end=time_end,
                equipment_used=equipment_used or None,
                client_mutation_id=(f.get("client_mutation_id") or f.get("_client_mutation_id")),
            )
            try:
                trip_id = AddTripUseCase.execute(cmd)
            except DomainError:
                raise
            except Exception:
                current_app.logger.exception("Completed trip API error")
                return _json_error("Nie udało się zapisać wyjazdu. Spróbuj ponownie.", 500)
            return jsonify({"success": True, "message": "✓ Wyjazd zapisany", "trip_id": trip_id})

        # Quick Trip is only a faster UI for StartTripUseCase. It always
        # creates one ACTIVE trip with a mandatory start odometer.
        cmd = StartTripCommand(
            vehicle_id=f.get("vehicle_id", ""),
            driver=f.get("driver", "").strip(),
            date_val=f.get("date", ""),
            time_start=f.get("time_start") or None,
            odo_start=f.get("odo_start") or None,
            purpose=purpose,
            added_by=session["username"],
            notes=f.get("notes", "").strip(),
            client_mutation_id=f.get("client_mutation_id") or f.get("_client_mutation_id"),
        )
        try:
            trip_id = StartTripUseCase.execute(cmd)
        except DomainError:
            raise
        except Exception:
            current_app.logger.exception("Trip API error")
            return _json_error("Nie udało się zapisać wyjazdu. Spróbuj ponownie.", 500)

        if not isinstance(trip_id, int):
            trip_id = None
        return jsonify({"success": True, "message": "✓ Wyjazd rozpoczęty", "trip_id": trip_id})

    @app.route("/api/trips/<int:trip_id>/finish", methods=["POST"], endpoint="api_finish_trip")
    @login_required
    @limiter.limit("30 per minute")
    def api_finish_trip(trip_id: int) -> ResponseReturnValue:
        f = request.form
        try:
            equipment_used = parse_trip_equipment_form(request.form)
        except ValueError as exc:
            return _json_error(str(exc), 400)
        cmd = FinishTripCommand(
            trip_id=str(trip_id),
            odo_end=f.get("odo_end") or None,
            time_end=f.get("time_end") or None,
            added_by=session["username"],
            client_mutation_id=f.get("client_mutation_id") or f.get("_client_mutation_id"),
            equipment_used=equipment_used or None,
            notes=f.get("notes"),
            is_admin=is_current_user_admin(),
        )
        try:
            result = FinishTripUseCase.execute(cmd)
        except DomainError:
            raise
        except Exception:
            current_app.logger.exception("Trip finish API error")
            return _json_error("Nie udało się zakończyć wyjazdu. Spróbuj ponownie.", 500)
        return jsonify({"success": True, "message": "✓ Wyjazd zakończony", "trip_id": result})

    @app.route("/api/trips/active", methods=["GET"], endpoint="api_active_trips")
    @login_required
    def api_active_trips() -> ResponseReturnValue:
        vid = request.args.get("vehicle_id")
        repo = UseCaseFactory.get_trip_repo()
        rows = repo.get_active_trips(vid if vid else None)
        active = rows[0] if rows else None
        if active is None:
            return jsonify({"success": True, "active": None})
        date_val = active.get("date")
        if date_val is not None and hasattr(date_val, "isoformat"):
            date_val = date_val.isoformat()
        return jsonify(
            {
                "success": True,
                "active": {
                    "id": active.get("id"),
                    "vehicle_id": active.get("vehicle_id"),
                    "vehicle_name": active.get("vehicle_name"),
                    "driver": active.get("driver"),
                    "purpose": active.get("purpose"),
                    "odo_start": active.get("odo_start"),
                    "date": date_val,
                    "time_start": active.get("time_start"),
                },
            }
        )

    # ── Write API: add fuel ───────────────────────────────────────────────

    @app.route("/api/fuel", methods=["POST"], endpoint="api_add_fuel")
    @login_required
    @limiter.limit("30 per minute")
    def api_add_fuel() -> ResponseReturnValue:
        f = request.form

        cmd = AddFuelCommand(
            vehicle_id=f.get("vehicle_id", ""),
            date_val=f.get("date", ""),
            driver=f.get("driver", "").strip(),
            odometer=f.get("odometer") or None,
            liters=f.get("liters") or None,
            cost=f.get("cost") or None,
            notes=f.get("notes", "").strip(),
            added_by=session["username"],
        )
        try:
            AddFuelUseCase.execute(cmd)
        except DomainError:
            raise
        except Exception:
            current_app.logger.exception("Fuel API error")
            return _json_error("Nie udało się zapisać tankowania. Spróbuj ponownie.", 500)

        return jsonify({"success": True, "message": "✓ Tankowanie zapisane"})

    # ── Write API: add maintenance ────────────────────────────────────────

    @app.route("/api/maintenance", methods=["POST"], endpoint="api_add_maintenance")
    @login_required
    @limiter.limit("30 per minute")
    def api_add_maintenance() -> ResponseReturnValue:
        f = request.form

        cmd = AddMaintenanceCommand(
            vehicle_id=f.get("vehicle_id", ""),
            date_val=f.get("date", ""),
            description=f.get("description", "").strip(),
            odometer=f.get("odometer") or None,
            cost=f.get("cost") or None,
            notes=f.get("notes", "").strip(),
            added_by=session["username"],
            status=f.get("status", "pending"),
            priority=f.get("priority", "medium"),
            due_date=f.get("due_date") or None,
        )
        try:
            AddMaintenanceUseCase.execute(cmd)
        except DomainError:
            raise
        except Exception:
            current_app.logger.exception("Maintenance API error")
            return _json_error("Nie udało się zapisać wpisu. Spróbuj ponownie.", 500)

        return jsonify({"success": True, "message": "✓ Wpis serwisowy zapisany"})

    # ── Quick Status API ──────────────────────────────────────────────────

    @app.route("/api/quick-status", endpoint="api_quick_status")
    @login_required
    @limiter.limit("60 per minute")
    def api_quick_status() -> ResponseReturnValue:
        """Return quick status for all vehicles: last trip, last fuel, overdue maintenance."""
        vehicle_repo = UseCaseFactory.get_vehicle_repo()
        dashboard_repo = UseCaseFactory.get_dashboard_repo()
        maintenance_repo = UseCaseFactory.get_maintenance_repo()

        vehicles = vehicle_repo.get_all()
        # Jeden odczyt kart pojazdów zamiast N+1 (repo i tak cache'uje wynik),
        # indeksowany po ID, żeby loader nie ignorował pojazdu z pętli.
        cards = dashboard_repo.get_vehicle_cards() or []
        cards_by_id = {c.get("id"): c for c in cards}
        # Jedno zapytanie z GROUP BY zamiast get_page() per pojazd.
        overdue_counts = maintenance_repo.get_overdue_counts()
        result = []
        for v in vehicles:
            vid = v["id"]
            card: dict = cards_by_id.get(vid, {})
            result.append(
                {
                    "id": vid,
                    "name": v["name"],
                    "plate": v.get("plate", ""),
                    "last_trip": card.get("last_trip_date", ""),
                    "last_fuel": card.get("last_fuel_date", ""),
                    "last_km": card.get("last_km"),
                    "overdue_count": overdue_counts.get(vid, 0),
                }
            )
        return jsonify(result)

    # ── Quick Fuel API ────────────────────────────────────────────────────

    @app.route("/api/quick-fuel", methods=["POST"], endpoint="api_quick_fuel")
    @login_required
    @limiter.limit("30 per minute")
    def api_quick_fuel() -> ResponseReturnValue:
        """Quick add fuel entry with minimal fields."""
        vehicle_id = request.form.get("vehicle_id")
        liters = request.form.get("liters")
        cost = request.form.get("cost", "")
        notes = request.form.get("notes", "")
        driver = request.form.get("driver", session.get("display_name", ""))
        date_val = request.form.get("date", date.today().isoformat())

        if not vehicle_id or not liters:
            return _json_error("Pojazd i litry są wymagane.", 400)
        try:
            vehicle_id_int = int(vehicle_id)
            liters_float = float(liters)
        except (ValueError, TypeError):
            return _json_error("Nieprawidłowe dane tankowania.", 400)
        cost_float = None
        if cost:
            try:
                cost_float = float(cost)
            except (ValueError, TypeError):
                return _json_error("Nieprawidłowy koszt.", 400)

        cmd = AddFuelCommand(
            vehicle_id=vehicle_id_int,
            date_val=normalize_iso_date(date_val) or date.today().isoformat(),
            driver=driver,
            odometer=None,
            liters=liters_float,
            cost=cost_float,
            notes=notes,
            added_by=session.get("username", ""),
        )
        try:
            AddFuelUseCase.execute(cmd)
        except DomainError:
            raise
        except Exception:
            current_app.logger.exception("Quick fuel API error")
            return _json_error("Nie udało się zapisać tankowania.", 500)

        return jsonify({"success": True, "message": "✓ Tankowanie zapisane"})

    # ── Quick Maintenance API ─────────────────────────────────────────────

    @app.route("/api/quick-maintenance", methods=["POST"], endpoint="api_quick_maintenance")
    @login_required
    @limiter.limit("30 per minute")
    def api_quick_maintenance() -> ResponseReturnValue:
        """Quick add maintenance entry with minimal fields."""
        vehicle_id = request.form.get("vehicle_id")
        description = request.form.get("description")
        priority = request.form.get("priority", "medium")
        notes = request.form.get("notes", "")

        if not vehicle_id or not description:
            return _json_error("Pojazd i opis są wymagane.", 400)

        try:
            vehicle_id_int = int(vehicle_id)
        except (ValueError, TypeError):
            return _json_error("Nieprawidlowy pojazd.", 400)

        cmd = AddMaintenanceCommand(
            vehicle_id=vehicle_id_int,
            date_val=date.today().isoformat(),
            odometer=None,
            description=description,
            cost=None,
            notes=notes,
            added_by=session.get("username", ""),
            status="pending",
            priority=priority,
            due_date=None,
        )
        try:
            AddMaintenanceUseCase.execute(cmd)
        except DomainError:
            raise
        except Exception:
            current_app.logger.exception("Quick maintenance API error")
            return _json_error("Nie udało się zapisać wpisu serwisowego.", 500)

        return jsonify({"success": True, "message": "✓ Wpis serwisowy zapisany"})

    # ── Search API ────────────────────────────────────────────────────────

    @app.route("/api/search", endpoint="api_search")
    @login_required
    @limiter.limit("30 per minute")
    def api_search() -> ResponseReturnValue:
        """Full-text search across trips, fuel, maintenance by notes/driver/purpose."""
        query = request.args.get("q", "").strip()
        return jsonify([public_row(row) for row in search_all(query)])

    # ── Audit History API ──────────────────────────────────────────────────

    @app.route("/api/history/<string:table>/<int:record_id>", endpoint="api_history")
    @login_required
    @limiter.limit("30 per minute")
    def api_history(table: str, record_id: int) -> ResponseReturnValue:
        """Return audit log entries for a specific record."""
        allowed_tables = {"trips": "Wyjazd", "fuel": "Tankowanie", "maintenance": "Serwis"}
        if table not in allowed_tables:
            return _json_error("Nieprawidłowa tabela.", 400)

        from backend.db import get_cursor, get_db

        conn = get_db()
        cur = get_cursor(conn)
        try:
            cur.execute(
                """
                SELECT created_at, username, action, details
                FROM audit_log
                WHERE object = %s
                  AND details LIKE %s
                ORDER BY created_at DESC
                LIMIT 50
                """,
                (allowed_tables[table], f"%ID: {record_id}%"),
            )
            entries = [dict(r) for r in cur.fetchall()]
        finally:
            cur.close()

        return jsonify(entries)

    # ── CSV Import API ────────────────────────────────────────────────────

    @app.route("/api/import/csv", methods=["POST"], endpoint="api_import_csv")
    @login_required
    @limiter.limit("10 per minute")
    def api_import_csv() -> ResponseReturnValue:
        """Import fuel entries from CSV file."""
        # Answers produced before the import ran say nothing about an earlier
        # attempt with the same key, so they carry no outcome marker and the
        # browser keeps its pending key.
        if "file" not in request.files:
            return _json_error("Brak pliku CSV.", 400)

        file = request.files["file"]
        if not file.filename or not file.filename.endswith(".csv"):
            return _json_error("Plik musi mieć rozszerzenie .csv.", 400)

        try:
            limit = csv_upload_limit_bytes()
            raw = file.read(limit + 1)
            if len(raw) > limit:
                return _json_error(f"Plik CSV jest zbyt duży (limit {format_size(limit)}).", 400)
            content = raw.decode("utf-8-sig")
            reader = csv.DictReader(io.StringIO(content))
            rows: list[dict[str, str]] = []
            truncated = False
            for row in reader:
                if len(rows) >= MAX_CSV_ROWS:
                    truncated = True
                    break
                rows.append(row)

            # One validated batch → one bulk insert, one cache invalidation,
            # one audit entry (see ImportFuelUseCase).
            import_key = (request.form.get("import_key") or "").strip() or None
            if import_key is not None and not IMPORT_KEY_PATTERN.fullmatch(import_key):
                return _json_error("Nieprawidłowy klucz importu.", 400)
            try:
                outcome = ImportFuelUseCase.execute_outcome(
                    ImportFuelCommand(
                        rows=rows,
                        added_by=session.get("username", ""),
                        import_key=import_key,
                        user_id=session.get("user_id"),
                    )
                )
            except DomainError:
                raise
            except Exception:
                # A failure while writing (e.g. the connection dropped around the
                # commit) does not say whether the batch was stored: report an
                # indeterminate write, not a file rejection, so callers keep the
                # key and reconcile before starting a new import.
                current_app.logger.exception("CSV import: unknown write outcome")
                return (
                    jsonify(
                        {
                            "success": False,
                            "outcome": "unknown",
                            "code": "import_outcome_unknown",
                            "message": (
                                "Nie wiadomo, czy import został zapisany. Sprawdź listę "
                                "tankowań albo logi systemowe i ponów ten sam plik "
                                "z tym samym kluczem importu."
                            ),
                        }
                    ),
                    500,
                )
            imported, errors = outcome.imported, outcome.skipped

            message = f"Zaimportowano {imported} wpisów, {errors} błędów."
            if outcome.replayed:
                message = (
                    "Ten plik został już zaimportowany: "
                    f"{imported} wpisów, {errors} błędów. Nic nie dodano ponownie."
                )
            if truncated:
                message += f" Przetworzono tylko pierwsze {MAX_CSV_ROWS} wierszy."
            if outcome.replayed:
                marker = "replayed"
            elif not outcome.final:
                # Batch without valid rows (keyed and without a receipt, or
                # unkeyed): nothing was written. The client keeps its key.
                marker = "no_rows"
            else:
                marker = "imported"
            return jsonify(
                {
                    "success": True,
                    "imported": imported,
                    "errors": errors,
                    "message": message,
                    "replayed": outcome.replayed,
                    # "imported"/"replayed": the outcome of this key is known.
                    # "no_rows": nothing was written by this request and the
                    # outcome of the key is not established.
                    "outcome": marker,
                }
            )
        except UnicodeDecodeError:
            current_app.logger.warning("CSV import: plik nie jest zakodowany w UTF-8")
            return _json_error("Plik CSV musi być zakodowany w UTF-8.", 400)
        except DomainError:
            # Raised by the use case before it writes: nothing was committed.
            raise
        except Exception:
            # Szczegóły wyjątku tylko do logów — klient dostaje komunikat ogólny.
            # The commit outcome is unknown here (e.g. the connection dropped
            # while committing), so no outcome marker: the browser keeps the key.
            current_app.logger.exception("CSV import error")
            return _json_error("Błąd odczytu pliku CSV.", 400)
