from unittest.mock import patch

import pytest
from flask import url_for

from app import create_app


@pytest.fixture()
def app():
    """Build the app lazily so importing this module runs no startup work."""
    with (
        patch("backend.db.apply_pending_migrations"),
        patch("backend.db.init_db"),
        patch("backend.db.log_schema_version"),
        patch("app.ensure_bootstrap_admin"),
    ):
        application = create_app()
    application.config["RATELIMIT_ENABLED"] = False
    yield application


def test_critical_endpoints_registered(app):
    endpoints = {rule.endpoint for rule in app.url_map.iter_rules()}
    expected = {
        "health",
        "dashboard",
        "login",
        "logout",
        "trips",
        "fuel",
        "maintenance",
        "report",
        "vehicles",
        "users",
        "delete_vehicle",
        "logs.logs_list",
        "api_add_trip",
        "api_add_fuel",
        "api_add_maintenance",
    }
    assert expected.issubset(endpoints)


def test_template_url_builders_do_not_break(app):
    with app.test_request_context():
        assert url_for("delete_vehicle", vid=1) == "/pojazdy/1/usun"
        assert url_for("fuel_delete", eid=10) == "/tankowania/10/usun"
        assert url_for("report") == "/raport"
        assert url_for("logs.logs_list") == "/logs"
