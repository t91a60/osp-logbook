"""Rendering tests for the UI pages finished in the frontend polish pass.

Most route tests mock render_template; these render the real Jinja
templates so syntax errors, broken markup and missing copy surface in CI.
"""

import re
from datetime import date
from unittest.mock import MagicMock, patch

VEHICLES = [
    {"id": 1, "name": "GBA 2,5/16 Jelcz", "plate": "KR 12345", "type": "GBA"},
    {"id": 2, "name": "SLRt Ford Ranger", "plate": "", "type": ""},
]


def _cursor(fetchall=None, fetchone=None):
    cur = MagicMock()
    cur.fetchall.return_value = fetchall or []
    cur.fetchone.return_value = fetchone
    return cur


def _html(response) -> str:
    return response.get_data(as_text=True)


def _assert_balanced_divs(html: str) -> None:
    opened = len(re.findall(r"<div[\s>]", html))
    closed = html.count("</div>")
    assert opened == closed, f"unbalanced <div>: {opened} opened, {closed} closed"


class TestTemplatesCompile:
    def test_every_template_compiles(self, app):
        """A formatter once mangled Jinja tags; every template must parse."""
        names = [n for n in app.jinja_env.list_templates() if n.endswith(".html")]
        assert len(names) > 20
        for name in names:
            app.jinja_env.get_template(name)


class TestEditPages:
    @patch("backend.routes.fuel.get_vehicles_cached", return_value=VEHICLES)
    @patch("backend.routes.fuel.GetFuelByIdUseCase.execute")
    def test_fuel_edit_renders_prefilled_form(self, mock_get, _vehicles, authenticated_client):
        mock_get.return_value = {
            "id": 10,
            "vehicle_id": 2,
            "date": date(2026, 12, 1),
            "driver": "Piotr Nowak",
            "odometer": 0,
            "liters": 41.5,
            "cost": None,
            "notes": "",
            "added_by": "testuser",
        }

        response = authenticated_client.get("/tankowania/10/edytuj")

        assert response.status_code == 200
        html = _html(response)
        assert '<option value="2" selected>SLRt Ford Ranger</option>' in html
        assert 'value="2026-12-01"' in html
        assert 'id="fe-odometer"' in html and 'value="0"' in html
        assert 'for="fe-liters"' in html
        # Imported quantities may have many decimals and be below 0.01 l.
        liters = re.search(r'<input id="fe-liters"[^>]*>', html)
        assert liters and 'step="any"' in liters.group(0) and 'type="number"' in liters.group(0)
        # No browser minimum: any positive quantity, however small, can be saved.
        assert "min=" not in liters.group(0)
        assert "required" in liters.group(0)
        assert "Zapisz zmiany" in html
        assert 'name="_csrf_token"' in html
        _assert_balanced_divs(html)

    @patch("backend.routes.maintenance.get_vehicles_cached", return_value=VEHICLES)
    @patch("backend.routes.maintenance.GetMaintenanceByIdUseCase.execute")
    def test_maintenance_edit_renders_selected_status_and_priority(
        self, mock_get, _vehicles, authenticated_client
    ):
        mock_get.return_value = {
            "id": 5,
            "vehicle_id": 1,
            "date": "2026-12-01",
            "description": "Przegląd techniczny",
            "odometer": None,
            "cost": 120.0,
            "notes": "",
            "status": "completed",
            "priority": "high",
            "due_date": None,
            "added_by": "testuser",
        }

        response = authenticated_client.get("/serwis/5/edytuj")

        assert response.status_code == 200
        html = _html(response)
        assert '<option value="1" selected>GBA 2,5/16 Jelcz</option>' in html
        assert '<option value="completed" selected>Wykonane</option>' in html
        assert '<option value="high" selected>Wysoki</option>' in html
        assert '<option value="pending" >Oczekuje</option>' in html
        assert "Przegląd techniczny" in html
        _assert_balanced_divs(html)

    @patch("backend.routes.maintenance.get_vehicles_cached", return_value=VEHICLES)
    @patch("backend.routes.maintenance.GetMaintenanceByIdUseCase.execute")
    def test_maintenance_edit_preserves_zero_odometer(
        self, mock_get, _vehicles, authenticated_client
    ):
        mock_get.return_value = {
            "id": 6,
            "vehicle_id": 1,
            "date": "2026-12-01",
            "description": "Przegląd zerowy",
            "odometer": 0,
            "cost": 0.0,
            "notes": "",
            "status": "pending",
            "priority": "medium",
            "due_date": None,
            "added_by": "testuser",
        }

        response = authenticated_client.get("/serwis/6/edytuj")

        assert response.status_code == 200
        html = _html(response)
        assert 'id="me-odometer"' in html
        assert 'name="odometer" class="form-input" value="0"' in html
        _assert_balanced_divs(html)


class TestImportPage:
    @patch("backend.routes.main.get_vehicles_cached", return_value=VEHICLES)
    def test_import_page_lists_vehicle_ids(self, _vehicles, authenticated_client):
        response = authenticated_client.get("/import")

        assert response.status_code == 200
        html = _html(response)
        assert 'id="importForm"' in html
        assert "vehicle_id = 1" in html and "vehicle_id = 2" in html
        assert "/api/import/csv" in html
        # The page script is an external file (script-src 'self'), no inline code.
        assert '<script src="/static/js/osp-import.js' in html
        _assert_balanced_divs(html)


class TestErrorPages:
    def test_404_page_is_polish_html(self, authenticated_client):
        response = authenticated_client.get("/nie-ma-takiej-strony")

        assert response.status_code == 404
        assert response.mimetype == "text/html"
        html = _html(response)
        assert "Nie znaleziono strony" in html
        assert "Wróć na start" in html
        assert "Not Found" not in html

    def test_404_for_anonymous_user_links_to_login(self, client):
        response = client.get("/nie-ma-takiej-strony")

        assert response.status_code == 404
        html = _html(response)
        assert "Przejdź do logowania" in html
        assert 'class="bottom-nav"' not in html

    def test_405_keeps_allow_header(self, authenticated_client):
        response = authenticated_client.post("/search", data={"_csrf_token": "valid-csrf-token"})

        assert response.status_code == 405
        assert "GET" in response.headers.get("Allow", "")
        assert "Niedozwolona operacja" in _html(response)

    @patch("backend.routes.equipment.get_cursor")
    @patch("backend.routes.equipment.get_db")
    def test_abort_description_is_shown(self, _db, mock_cursor, authenticated_client):
        mock_cursor.return_value = _cursor()

        response = authenticated_client.get("/sprzet?vehicle_id=abc")

        assert response.status_code == 400
        assert "Nieprawidłowy identyfikator pojazdu." in _html(response)

    def test_api_errors_are_not_rendered_as_pages(self, authenticated_client):
        response = authenticated_client.get("/api/nie-ma-takiego-endpointu")

        assert response.status_code == 404
        assert "Nie znaleziono strony" not in _html(response)


class TestAdminPages:
    @patch("backend.routes.admin.get_cursor")
    @patch("backend.routes.admin.get_db")
    def test_users_page_exposes_role_and_2fa_actions(self, _db, mock_cursor, admin_client):
        mock_cursor.return_value = _cursor(
            fetchall=[
                {
                    "id": 1,
                    "username": "admin",
                    "display_name": "Admin User",
                    "is_admin": True,
                    "totp_enabled": False,
                },
                {
                    "id": 2,
                    "username": "jkowalski",
                    "display_name": "Jan Kowalski",
                    "is_admin": False,
                    "totp_enabled": True,
                },
            ]
        )

        response = admin_client.get("/uzytkownicy")

        assert response.status_code == 200
        html = _html(response)
        assert 'name="is_admin" value="1"' in html
        assert html.count('value="reset_2fa"') == 1
        assert "2FA włączone" in html
        # Own account cannot be deleted from the UI.
        assert html.count('value="delete"') == 1
        assert 'minlength="12"' in html
        assert "Uzytkownik" not in html and "Haslo" not in html
        _assert_balanced_divs(html)

    @patch("backend.routes.admin.UseCaseFactory.get_vehicle_repo")
    def test_vehicles_page_markup_is_balanced(self, mock_repo, admin_client):
        mock_repo.return_value.get_all.return_value = VEHICLES

        response = admin_client.get("/pojazdy")

        assert response.status_code == 200
        html = _html(response)
        assert '<span class="badge">GBA</span>' in html
        assert "Brak numeru rejestracyjnego" in html
        assert "/pojazdy/1/edytuj" in html and "/sprzet?vehicle_id=2" in html
        assert "BOOT" not in html
        _assert_balanced_divs(html)

    @patch("backend.routes.admin.UseCaseFactory.get_vehicle_repo")
    def test_vehicle_edit_keeps_custom_type(self, mock_repo, admin_client):
        mock_repo.return_value.get_by_id.return_value = {
            "id": 1,
            "name": "GBA",
            "plate": "KR 1",
            "type": "GBA 2,5/16",
        }

        response = admin_client.get("/pojazdy/1/edytuj")

        assert response.status_code == 200
        html = _html(response)
        assert 'name="type"' in html and 'value="GBA 2,5/16"' in html
        assert 'list="vehicle-type-options"' in html


def _item(item_id, name, vname, category, vehicle_id):
    return {
        "id": item_id,
        "name": name,
        "vname": vname,
        "category": category,
        "quantity": 1,
        "unit": "szt",
        "notes": "",
        "vehicle_id": vehicle_id,
    }


class TestListPages:
    @patch("backend.routes.equipment.get_vehicles_cached", return_value=VEHICLES)
    @patch("backend.routes.equipment.get_cursor")
    @patch("backend.routes.equipment.get_db")
    def test_equipment_groups_by_vehicle_and_category(
        self, _db, mock_cursor, _vehicles, admin_client
    ):
        mock_cursor.return_value = _cursor(
            fetchall=[
                _item(1, "Pilarka", "GBA", "Pilarstwo", 1),
                _item(2, "Wąż W-52", "GBA", "Sprzęt wodny", 1),
                _item(3, "Nosze", "SLRt", "Ratownictwo medyczne", 2),
            ]
        )

        response = admin_client.get("/sprzet")

        assert response.status_code == 200
        html = _html(response)
        assert html.count('class="list-section"') == 3
        assert "wybierz pojazd z listy powyżej" in html
        _assert_balanced_divs(html)

    @patch("backend.routes.equipment.get_vehicles_cached", return_value=VEHICLES)
    @patch("backend.routes.equipment.get_cursor")
    @patch("backend.routes.equipment.get_db")
    def test_equipment_headings_are_per_vehicle_not_per_name(
        self, _db, mock_cursor, _vehicles, admin_client
    ):
        # "gba" vs "GBA" (case only) and two vehicles with the exact same name.
        mock_cursor.return_value = _cursor(
            fetchall=[
                _item(1, "Pilarka", "GBA", "Pilarstwo", 1),
                _item(2, "Wąż", "GBA", "Pilarstwo", 2),
                _item(3, "Nosze", "gba", "Pilarstwo", 3),
            ]
        )

        html = _html(admin_client.get("/sprzet"))

        assert html.count('<h2 class="section-title') == 3
        assert html.count(">GBA</h2>") == 2
        assert html.count(">gba</h2>") == 1
        assert html.count('class="list-section"') == 3

    @patch("backend.routes.logs.get_cursor")
    @patch("backend.routes.logs.get_db")
    def test_logs_empty_state(self, _db, mock_cursor, admin_client):
        mock_cursor.return_value = _cursor(fetchall=[], fetchone={"count": 0})

        response = admin_client.get("/logs")

        assert response.status_code == 200
        html = _html(response)
        assert "Brak wpisów w dzienniku." in html
        assert 'class="back-link"' in html


class TestQuickTripSheetMarkup:
    @patch("backend.routes.main.GetDashboardUseCase.execute")
    @patch("backend.routes.main.get_or_set")
    def test_quick_trip_sheet_is_modal_dialog_with_inline_error(
        self, mock_get_or_set, mock_execute, authenticated_client
    ):
        from backend.application.dashboard import (
            DashboardResult,
            DashboardStats,
            VehicleCard,
        )

        mock_execute.return_value = DashboardResult(
            vehicle_cards=[
                VehicleCard(
                    id=1,
                    name="GBA",
                    plate="KR1",
                    type="gaśniczy",
                    last_km=12345,
                    last_trip_date=date.today().isoformat(),
                    days_ago=0,
                ),
            ],
            recent_trips=[],
            recent_fuel=[],
            stats=DashboardStats(trips=0, fuel=0, maintenance=0),
            generated_on=date.today().isoformat(),
        )
        mock_get_or_set.side_effect = lambda _key, ttl_seconds, loader: loader()

        response = authenticated_client.get("/")

        assert response.status_code == 200
        html = _html(response)
        assert re.search(r'<dialog[^>]*id="quickTripSheet"', html)
        assert 'id="quickTripBackdrop"' not in html
        assert re.search(r'<p[^>]*id="quickTripError"[^>]*role="alert"', html) or re.search(
            r'<p[^>]*role="alert"[^>]*id="quickTripError"', html
        )


class TestPrintVehicleLogPage:
    def test_print_vehicle_log_splits_colgroups_for_header_scopes(self, app):
        with app.test_request_context("/report/print/1/2026-12"):
            from flask import render_template

            html = render_template(
                "print_vehicle_log.html",
                vehicle={"id": 1, "name": "GBA 2,5/16 Jelcz", "plate": "ST 12345", "type": "GBA"},
                period="2026-12",
                period_label="Grudzień 2026",
                first_day="2026-12-01",
                last_day="2026-12-31",
                generated_on="2026-12-18",
                rows=[],
                folio_sum=0,
                carry_over=0,
                period_total=0,
            )

        assert html.count("<colgroup>") == 2
        left_group = html.split("<colgroup>")[1].split("</colgroup>")[0]
        right_group = html.split("<colgroup>")[2].split("</colgroup>")[0]
        assert left_group.count("<col>") == 4
        assert right_group.count("<col>") == 5
        assert 'scope="colgroup" class="group-head" colspan="4">Lewa strona<' in html
        assert 'scope="colgroup" class="group-head" colspan="5">Prawa strona<' in html
