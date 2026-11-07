from contextlib import ExitStack
from unittest.mock import MagicMock, patch

import pytest

from backend.application.maintenance import CompleteMaintenanceCommand, CompleteMaintenanceUseCase
from backend.domain.exceptions import ForbiddenError

MUTATIONS = [
    "/tankowania/19/edytuj",
    "/tankowania/19/usun",
    "/serwis/19/edytuj",
    "/serwis/19/usun",
    "/serwis/19/complete",
    "/serwis/19/next",
    "/wyjazdy/19/usun",
]


@pytest.fixture
def mutation_database():
    conn = MagicMock()
    cursor = MagicMock()
    cursor.fetchone.return_value = {
        "id": 19,
        "vehicle_id": 1,
        "added_by": "owner",
        "status": "pending",
        "date": "2026-05-01",
        "driver": "Jan",
        "liters": 20,
        "cost": None,
        "odometer": 100,
        "notes": "",
        "description": "Przegląd",
        "priority": "medium",
        "due_date": "2026-05-02",
    }
    with ExitStack() as stack:
        for module in ["fuel", "maintenance", "trips"]:
            prefix = f"backend.infrastructure.repositories.{module}"
            stack.enter_context(patch(f"{prefix}.get_db", return_value=conn))
            stack.enter_context(patch(f"{prefix}.get_cursor", return_value=cursor))
            stack.enter_context(patch(f"{prefix}.invalidate_prefix"))
            stack.enter_context(
                patch(f"backend.routes.{module}.get_vehicles_cached", return_value=[])
            )
        stack.enter_context(
            patch(
                "backend.infrastructure.repositories.vehicles.VehicleRepository.get_active",
                return_value={"id": 1},
            )
        )
        audit = stack.enter_context(patch("backend.services.audit_service.AuditService.log"))
        yield conn, cursor, audit


def submit(client, path):
    with client.session_transaction() as sess:
        csrf = sess["_csrf_token"]
    return client.post(
        path,
        data={
            "_csrf_token": csrf,
            "vehicle_id": "1",
            "date": "2026-05-01",
            "driver": "Jan",
            "description": "Przegląd",
            "liters": "20",
        },
    )


@pytest.mark.parametrize("path", MUTATIONS)
@pytest.mark.parametrize("role_state", ["revoked", "unavailable"])
def test_stale_admin_cannot_mutate_another_users_record(
    authenticated_client,
    mutation_database,
    path,
    role_state,
):
    conn, cursor, audit = mutation_database
    with authenticated_client.session_transaction() as sess:
        sess["is_admin"] = True
    with patch("backend.db.get_db") as role_db, patch("backend.db.get_cursor") as role_cursor:
        role_cursor.return_value.fetchone.return_value = {"is_admin": False}
        if role_state == "unavailable":
            role_db.side_effect = RuntimeError("role database unavailable")
        response = submit(authenticated_client, path)

    assert response.status_code in (302, 403)
    conn.commit.assert_not_called()
    audit.assert_not_called()
    assert all(call.args[0].lstrip().startswith("SELECT") for call in cursor.execute.call_args_list)


@pytest.mark.parametrize("path", ["/tankowania/19/edytuj", "/serwis/19/edytuj"])
def test_stale_admin_cannot_open_another_users_edit_form(
    authenticated_client,
    mutation_database,
    path,
):
    with authenticated_client.session_transaction() as sess:
        sess["is_admin"] = True
    module = "fuel" if path.startswith("/tankowania") else "maintenance"
    with patch(f"backend.routes.{module}.render_template", return_value="edit form") as render:
        response = authenticated_client.get(path)
    assert response.status_code == 302
    assert response.headers["Location"].endswith("/")
    render.assert_not_called()


@pytest.mark.parametrize("path", MUTATIONS)
@pytest.mark.parametrize("actor", ["owner", "owner_role_unavailable", "verified_admin"])
def test_owner_or_freshly_verified_admin_can_mutate(
    authenticated_client,
    mutation_database,
    path,
    actor,
):
    conn, _, audit = mutation_database
    with authenticated_client.session_transaction() as sess:
        sess["username"] = "administrator" if actor == "verified_admin" else "owner"
        sess["is_admin"] = False
    with patch("backend.db.get_db") as role_db, patch("backend.db.get_cursor") as role_cursor:
        role_cursor.return_value.fetchone.return_value = {"is_admin": actor == "verified_admin"}
        if actor == "owner_role_unavailable":
            role_db.side_effect = RuntimeError("role database unavailable")
        response = submit(authenticated_client, path)
    assert response.status_code == 302
    conn.commit.assert_called_once()
    audit.assert_called_once()


def test_maintenance_authorization_precedes_completion():
    repo = MagicMock()
    repo.get_by_id.return_value = {"id": 19, "added_by": "owner"}
    repo.complete.return_value = {"id": 19, "added_by": "owner"}
    with (
        patch("backend.application.maintenance.AuditService.log") as audit,
        pytest.raises(ForbiddenError),
    ):
        CompleteMaintenanceUseCase(repo).execute_instance(
            CompleteMaintenanceCommand(entry_id=19, requester="other"),
        )
    repo.complete.assert_not_called()
    audit.assert_not_called()
