"""
Main routes — dashboard and service worker.

The dashboard route delegates to GetDashboardUseCase which lives in the
application layer (no Flask).  The route itself remains thin:
  - Auth guard (@login_required)
  - Cache wrapper (get_or_set)
  - Template rendering
"""

import hashlib
import os
from datetime import date
from typing import Any

from flask import Flask, current_app, make_response, render_template, request
from flask.typing import ResponseReturnValue

# Application layer — imported lazily inside the view to support mocking in
# tests that patch get_db / get_cursor directly on this module (legacy mocks
# still pass because get_or_set is mocked to call the loader directly).
from backend.application.dashboard import GetDashboardUseCase
from backend.helpers import login_required
from backend.services.cache_service import get_or_set


def register_routes(app: Flask) -> None:
    @app.route("/sw.js", endpoint="sw")
    def sw() -> ResponseReturnValue:
        static_root = os.path.realpath(os.path.join(current_app.root_path, "static"))
        cache_assets = ["main.css", "mobile.css", "login.css", "app.js", "manifest.json"]
        version_seed = []
        for asset_name in cache_assets:
            asset_path = os.path.realpath(os.path.join(static_root, asset_name))
            if asset_path.startswith(static_root + os.sep):
                try:
                    version_seed.append(f"{asset_name}:{int(os.path.getmtime(asset_path))}")
                except (OSError, ValueError):
                    version_seed.append(f"{asset_name}:0")
        sw_path = os.path.realpath(os.path.join(static_root, "sw.js"))
        with open(sw_path, encoding="utf-8") as sw_file:
            sw_text = sw_file.read()

        version_hash = hashlib.sha1("|".join(version_seed).encode("utf-8")).hexdigest()[:12]
        cache_name = f"osp-logbook-{version_hash}"
        response = make_response(sw_text.replace("__SW_CACHE_NAME__", cache_name))
        response.headers["Content-Type"] = "application/javascript"
        response.headers["Service-Worker-Allowed"] = "/"
        response.headers["Cache-Control"] = "no-cache, no-store, must-revalidate"
        return response

    @app.route("/", endpoint="dashboard")
    @login_required
    def dashboard() -> ResponseReturnValue:
        # get_or_set caches the DashboardResult for 20 s.
        # The loader returns a plain dict for cache serialisation compatibility.
        def _loader() -> dict[str, Any]:
            result = GetDashboardUseCase.execute()
            # Convert frozen dataclasses to dicts for cache-layer compatibility
            # (the cache stores arbitrary Python objects in-process, so this is
            #  fine; we do it anyway so the template context keys are unchanged).
            return {
                "vehicle_cards": [
                    {
                        "id": c.id,
                        "name": c.name,
                        "plate": c.plate,
                        "type": c.type,
                        "last_km": c.last_km,
                        "last_trip_date": c.last_trip_date,
                        "days_ago": c.days_ago,
                    }
                    for c in result.vehicle_cards
                ],
                "recent_trips": result.recent_trips,
                "recent_fuel": result.recent_fuel,
                "stats": {
                    "trips": result.stats.trips,
                    "fuel": result.stats.fuel,
                    "maintenance": result.stats.maintenance,
                },
            }

        payload = get_or_set("dashboard:snapshot:v1", ttl_seconds=20, loader=_loader)

        # Get overdue maintenance counts per vehicle
        overdue_counts: dict[int, int] = {}
        try:
            from backend.db import get_cursor, get_db

            conn = get_db()
            cur = get_cursor(conn)
            try:
                cur.execute(
                    "SELECT vehicle_id, COUNT(*) AS cnt FROM maintenance "
                    "WHERE deleted_at IS NULL AND status != 'completed' "
                    "AND due_date < CURRENT_DATE GROUP BY vehicle_id"
                )
                for row in cur.fetchall():
                    overdue_counts[row["vehicle_id"]] = row["cnt"]
            finally:
                cur.close()
        except Exception:
            pass

        for card in payload["vehicle_cards"]:
            card["overdue_count"] = overdue_counts.get(card["id"], 0)

        # Build overdue summary for notification
        total_overdue = sum(overdue_counts.values())
        overdue_vehicles = [
            c["name"] for c in payload["vehicle_cards"] if c.get("overdue_count", 0) > 0
        ]

        return render_template(
            "dashboard.html",
            vehicle_cards=payload["vehicle_cards"],
            recent_trips=payload["recent_trips"],
            recent_fuel=payload["recent_fuel"],
            stats=payload["stats"],
            today=date.today().isoformat(),
            total_overdue=total_overdue,
            overdue_vehicles=overdue_vehicles,
        )

    @app.route("/search", endpoint="search")
    @login_required
    def search() -> ResponseReturnValue:
        query = request.args.get("q", "").strip()
        results: list[dict] = []
        if len(query) >= 2:
            from backend.db import get_cursor, get_db

            conn = get_db()
            cur = get_cursor(conn)
            try:
                pattern = f"%{query}%"
                cur.execute(
                    "SELECT 'trip' AS type, t.id, t.date, t.driver, t.purpose, v.name AS vname "
                    "FROM trips t JOIN vehicles v ON t.vehicle_id = v.id "
                    "WHERE t.deleted_at IS NULL "
                    "AND (t.driver ILIKE %s OR t.purpose ILIKE %s OR t.notes ILIKE %s) "
                    "ORDER BY t.date DESC LIMIT 20",
                    (pattern, pattern, pattern),
                )
                results.extend([dict(r) for r in cur.fetchall()])

                cur.execute(
                    "SELECT 'fuel' AS type, f.id, f.date, f.driver, f.notes, v.name AS vname "
                    "FROM fuel f JOIN vehicles v ON f.vehicle_id = v.id "
                    "WHERE f.deleted_at IS NULL "
                    "AND (f.driver ILIKE %s OR f.notes ILIKE %s) "
                    "ORDER BY f.date DESC LIMIT 20",
                    (pattern, pattern),
                )
                results.extend([dict(r) for r in cur.fetchall()])

                cur.execute(
                    "SELECT 'maintenance' AS type, m.id, m.date, m.description, v.name AS vname "
                    "FROM maintenance m JOIN vehicles v ON m.vehicle_id = v.id "
                    "WHERE m.deleted_at IS NULL "
                    "AND (m.description ILIKE %s OR m.notes ILIKE %s) "
                    "ORDER BY m.date DESC LIMIT 20",
                    (pattern, pattern),
                )
                results.extend([dict(r) for r in cur.fetchall()])
            finally:
                cur.close()

        return render_template("search.html", query=query, results=results)

    @app.route("/import", endpoint="import_csv")
    @login_required
    def import_csv_page() -> ResponseReturnValue:
        return render_template("import.html")
