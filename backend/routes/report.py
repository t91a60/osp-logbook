from datetime import date

from flask import Flask, abort, render_template, request
from flask.typing import ResponseReturnValue

from backend.application.report import GenerateReportUseCase, ReportQuery, _resolve_period
from backend.db import get_cursor, get_db
from backend.helpers import login_required, parse_positive_int
from backend.services.cache_service import get_vehicles_cached

_POLISH_MONTHS = [
    "styczeń",
    "luty",
    "marzec",
    "kwiecień",
    "maj",
    "czerwiec",
    "lipiec",
    "sierpień",
    "wrzesień",
    "październik",
    "listopad",
    "grudzień",
]


def register_routes(app: Flask) -> None:
    from app import get_limiter

    limiter = get_limiter()

    @app.route("/raport", endpoint="report")
    @login_required
    @limiter.limit("30 per minute")
    def report() -> ResponseReturnValue:
        today = date.today()
        month_str = request.args.get("month", today.strftime("%Y-%m"))
        vid = parse_positive_int(request.args.get("vehicle_id"), default=0)
        vehicles = get_vehicles_cached()

        result = GenerateReportUseCase.execute(
            ReportQuery(month_str=month_str, vehicle_id=vid),
            vehicles,
        )

        return render_template(
            "report.html",
            vehicles=result.vehicles,
            trip_summary=result.trip_summary,
            fuel_by_vid=result.fuel_by_vid,
            maint_by_vid=result.maint_by_vid,
            trip_entries=result.trip_entries,
            equipment_usage=result.equipment_usage,
            total_km=result.total_km,
            period_label=result.period_label,
            report_vehicle=result.report_vehicle,
            month_str=result.month_str,
            selected_vehicle=result.selected_vehicle,
            first_day=result.first_day,
            last_day=result.last_day,
        )

    @app.route("/report/print/<int:vehicle_id>/<path:period>", endpoint="report_print")
    @login_required
    @limiter.limit("30 per minute")
    def report_print(vehicle_id: int, period: str) -> ResponseReturnValue:
        conn = get_db()
        cur = get_cursor(conn)
        try:
            cur.execute("SELECT * FROM vehicles WHERE id = %s", (vehicle_id,))
            vehicle = cur.fetchone()
            if not vehicle:
                abort(404)

            _, first_day, last_day, period_label = _resolve_period(period, date.today())
            generated_on = date.today().isoformat()

            cur.execute(
                """
                SELECT date, driver, purpose, odo_start, odo_end, notes
                FROM trips
                WHERE vehicle_id = %s
                  AND deleted_at IS NULL
                  AND date BETWEEN %s AND %s
                ORDER BY date, created_at
                """,
                (vehicle_id, first_day, last_day),
            )
            trip_rows = cur.fetchall()

            rows = []
            total_km = 0
            for index, row in enumerate(trip_rows, start=1):
                trip_km = 0
                if row["odo_start"] is not None and row["odo_end"] is not None:
                    trip_km = row["odo_end"] - row["odo_start"]
                total_km += trip_km
                rows.append(
                    {
                        "no": index,
                        "date": row["date"],
                        "driver": row["driver"],
                        "purpose": row["purpose"],
                        "odo_start": row["odo_start"] if row["odo_start"] is not None else "",
                        "odo_end": row["odo_end"] if row["odo_end"] is not None else "",
                        "trip_km": trip_km if trip_km else "",
                        "route_desc": row["purpose"],
                        "remarks": row["notes"] or "",
                    }
                )

            cur.execute(
                """
                SELECT MAX(COALESCE(odo_end, odo_start)) AS km
                FROM trips
                WHERE vehicle_id = %s
                  AND deleted_at IS NULL
                  AND date < %s
                """,
                (vehicle_id, first_day),
            )
            carry_row = cur.fetchone()
            carry_over = (carry_row["km"] or 0) if carry_row else 0
            period_total = carry_over + total_km
        finally:
            cur.close()

        return render_template(
            "print_vehicle_log.html",
            vehicle=vehicle,
            rows=rows,
            period_label=period_label,
            first_day=first_day,
            last_day=last_day,
            generated_on=generated_on,
            folio_sum=total_km,
            carry_over=carry_over,
            period_total=period_total,
        )
