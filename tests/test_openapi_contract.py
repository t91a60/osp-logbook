"""Contract tests: ``backend/openapi.py`` must describe what the app really does.

The specification is served to clients at ``/api/openapi.json``. A generated
client follows it literally, so a documented JSON body or a documented 201
that no handler produces is a broken contract, not a cosmetic detail.
"""

from __future__ import annotations

import inspect
import re
from collections.abc import Iterator
from typing import Any
from unittest.mock import patch

import pytest

from backend.openapi import build_openapi

# Independent oracle: the only content types ``request.form`` can be parsed from.
FORM_CONTENT_TYPES = ("application/x-www-form-urlencoded", "multipart/form-data")

_HTTP_METHODS = {"get", "put", "post", "delete", "patch", "options", "head"}
_PATH_PARAM = re.compile(r"<[^>]*?:?([A-Za-z_][A-Za-z0-9_]*)>")
_MUTATING = {"post", "put", "patch", "delete"}


def _canonical_rule(rule: str) -> str:
    """Flask rule ``/api/vehicle/<int:vid>/last_km`` -> OpenAPI ``/api/vehicle/{vid}/last_km``."""
    return _PATH_PARAM.sub(r"{\1}", rule)


def _operations(spec: dict[str, Any]) -> Iterator[tuple[str, str, dict[str, Any]]]:
    for path, item in spec["paths"].items():
        for method, operation in item.items():
            if method.lower() in _HTTP_METHODS:
                yield path, method.lower(), operation


def _rules(app: Any) -> dict[str, Any]:
    return {_canonical_rule(rule.rule): rule for rule in app.url_map.iter_rules()}


def _view_source(app: Any, path: str, method: str) -> str:
    """Source of the real view function, unwrapped past login_required/limiter."""
    rule = _rules(app)[path]
    assert method.upper() in rule.methods, f"{method.upper()} {path} is not routed"
    view = app.view_functions[rule.endpoint]
    return inspect.getsource(inspect.unwrap(view))


def _success_codes(path: str, method: str) -> list[int]:
    responses = build_openapi()["paths"][path][method]["responses"]
    return sorted(int(code) for code in responses if code.startswith("2"))


class TestDocumentedPathsExist:
    def test_every_documented_path_is_routed(self, app):
        spec = build_openapi()
        routed = set(_rules(app))
        missing = sorted(set(spec["paths"]) - routed)
        assert not missing, f"OpenAPI documents paths that Flask does not serve: {missing}"

    def test_every_documented_method_is_routed(self, app):
        rules = _rules(app)
        unsupported = [
            f"{method.upper()} {path}"
            for path, method, _ in _operations(build_openapi())
            if method.upper() not in rules[path].methods
        ]
        assert not unsupported, f"OpenAPI documents unsupported methods: {unsupported}"


class TestRequestBodiesMatchHandlers:
    def test_form_handlers_document_form_bodies_not_json(self, app):
        """A handler reading ``request.form`` must not advertise a JSON body."""
        form_paths: set[str] = set()
        offenders: list[str] = []

        for path, method, operation in _operations(build_openapi()):
            if method != "post":
                continue
            if "request.form" not in _view_source(app, path, method):
                continue

            form_paths.add(path)
            declared = set(operation.get("requestBody", {}).get("content", {}))
            if not declared:
                offenders.append(f"{path}: reads request.form but documents no body")
            elif declared - set(FORM_CONTENT_TYPES):
                offenders.append(
                    f"{path}: documents {sorted(declared)}, handler reads request.form"
                )

        assert not offenders, "Form endpoints with a wrong body contract: " + "; ".join(offenders)
        # Guard against a vacuous pass: the endpoints this task is about must be checked.
        assert {"/api/trips", "/api/fuel", "/api/maintenance"} <= form_paths

    def test_file_upload_handler_documents_multipart(self, app):
        upload_paths: set[str] = set()
        for path, method, operation in _operations(build_openapi()):
            if method != "post":
                continue
            if "request.files" not in _view_source(app, path, method):
                continue
            upload_paths.add(path)
            declared = set(operation.get("requestBody", {}).get("content", {}))
            assert "multipart/form-data" in declared, f"{path} reads request.files"
            assert "application/json" not in declared, f"{path} does not read JSON"

        assert "/api/import/csv" in upload_paths

    def test_mutating_operations_accept_csrf_header_or_form_token(self):
        """csrf_protect accepts X-CSRFToken or the ``_csrf_token`` form field."""
        problems: list[str] = []
        for path, method, operation in _operations(build_openapi()):
            if method not in _MUTATING:
                continue
            headers = [
                param
                for param in operation.get("parameters", [])
                if param.get("in") == "header" and param.get("name") == "X-CSRFToken"
            ]
            if not headers:
                problems.append(f"{method.upper()} {path}: no X-CSRFToken parameter")
                continue
            header = headers[0]
            if header.get("required") is not False:
                problems.append(f"{method.upper()} {path}: CSRF header must be optional")
            if "_csrf_token" not in header.get("description", ""):
                problems.append(f"{method.upper()} {path}: description must document _csrf_token")

        assert not problems, "CSRF contract is not header-or-form-token: " + "; ".join(problems)


def _form_schema(path: str, method: str = "post") -> dict[str, Any]:
    content = build_openapi()["paths"][path][method]["requestBody"]["content"]
    return content["application/x-www-form-urlencoded"]["schema"]


class TestRequiredFieldsMatchHandlers:
    def test_trip_purpose_may_arrive_as_select_or_free_text(self):
        """The handler resolves purpose from purpose_select or purpose (api.py)."""
        schema = _form_schema("/api/trips")
        assert {"vehicle_id", "date", "driver"} <= set(schema["required"])
        assert "purpose" not in schema["required"]
        alternatives = schema.get("anyOf", [])
        assert {"required": ["purpose"]} in alternatives
        assert {"required": ["purpose_select"]} in alternatives

    def test_login_documents_password_and_mfa_steps(self):
        """Step 2 posts only twofa_code; username/password belong to step 1."""
        alternatives = _form_schema("/login").get("anyOf", [])
        required_sets = [tuple(branch.get("required", [])) for branch in alternatives]
        assert ("username", "password") in required_sets
        assert ("twofa_code",) in required_sets


_POST_CASES = [
    (
        "/api/trips",
        "backend.routes.api.StartTripUseCase.execute",
        {"vehicle_id": "1", "date": "2024-01-01", "driver": "Jan", "odo_start": "1000"},
    ),
    (
        "/api/fuel",
        "backend.routes.api.AddFuelUseCase.execute",
        {"vehicle_id": "1", "date": "2024-01-01", "driver": "Jan", "liters": "30"},
    ),
    (
        "/api/maintenance",
        "backend.routes.api.AddMaintenanceUseCase.execute",
        {"vehicle_id": "1", "date": "2024-01-01", "description": "Wymiana oleju"},
    ),
]


class TestSuccessCodesMatchHandlers:
    @pytest.mark.parametrize("path,execute_target,form", _POST_CASES)
    def test_documented_success_code_is_the_one_returned(
        self, path, execute_target, form, authenticated_client
    ):
        with authenticated_client.session_transaction() as sess:
            csrf = sess["_csrf_token"]

        with patch(execute_target, return_value=1):
            response = authenticated_client.post(path, data={"_csrf_token": csrf, **form})

        documented = _success_codes(path, "post")
        assert documented == [200], f"{path} must document the 200 it returns, not {documented}"
        assert response.status_code in documented, (
            f"POST {path} answered {response.status_code}, spec documents {documented}"
        )

    def test_write_endpoints_do_not_document_201(self):
        offenders = [
            path
            for path in ("/api/trips", "/api/fuel", "/api/maintenance")
            if 201 in _success_codes(path, "post")
        ]
        assert not offenders, f"Handlers answer 200, not 201: {offenders}"


class TestLoginResponseContract:
    def test_login_documents_csrf_rejection_for_json_clients(self):
        """Browser form: 302 to /login; JSON/AJAX: 403 with csrf_invalid."""
        responses = build_openapi()["paths"]["/login"]["post"]["responses"]
        assert {"302", "403"} <= set(responses)
        assert "/login" in responses["302"]["description"]
        assert "csrf_invalid" in responses["403"]["description"]


class TestSessionAndLimitsContract:
    def test_expiring_get_operations_document_401_next_to_302(self):
        """Idle-expired sessions answer JSON clients with 401 (app_setup.expired_session)."""
        missing = [
            path
            for path, method, operation in _operations(build_openapi())
            if method == "get"
            and "302" in operation["responses"]
            and "401" not in operation["responses"]
        ]
        assert not missing, f"GET operations with 302 but no 401: {missing}"

    def test_login_302_does_not_claim_location_tells_outcomes_apart(self):
        description = build_openapi()["paths"]["/login"]["post"]["responses"]["302"]["description"]
        assert "/api/session" in description
        assert "rozróżnia oba przypadki" not in description

    def test_csrf_header_explains_how_to_get_a_token_before_login(self):
        header = build_openapi()["paths"]["/login"]["post"]["parameters"][0]
        assert "GET /login" in header["description"]
        assert "_csrf_token" in header["description"]

    def test_csv_import_documents_the_production_request_cap(self):
        operation = build_openapi()["paths"]["/api/import/csv"]["post"]
        assert "413" in operation["responses"]
        file_schema = operation["requestBody"]["content"]["multipart/form-data"]["schema"]
        assert "2 MiB" in file_schema["properties"]["file"]["description"]


class TestEveryApiRouteIsDocumented:
    # The spec itself is served here; documenting it would be circular.
    _EXEMPT = {"/api/openapi.json"}

    def test_no_api_route_is_missing_from_the_spec(self, app):
        documented = {(path, method) for path, method, _ in _operations(build_openapi())}
        missing = sorted(
            f"{method.upper()} {path}"
            for path, rule in _rules(app).items()
            if path.startswith("/api/") and path not in self._EXEMPT
            for method in rule.methods - {"HEAD", "OPTIONS"}
            if (path, method.lower()) not in documented
        )
        assert not missing, f"API routes absent from the OpenAPI document: {missing}"

    def test_csrf_bootstrap_endpoint_is_documented(self):
        """The CSRF header text sends clients to /api/session, so it must exist in the spec."""
        spec = build_openapi()
        assert "get" in spec["paths"]["/api/session"]
        assert {"200", "401"} <= set(spec["paths"]["/api/session"]["get"]["responses"])

    def test_finish_trip_requires_the_end_odometer(self):
        operation = build_openapi()["paths"]["/api/trips/{trip_id}/finish"]["post"]
        schema = operation["requestBody"]["content"]["multipart/form-data"]["schema"]
        assert schema["required"] == ["odo_end"]
