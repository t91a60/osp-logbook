"""Tests for backend/routes/admin.py — admin operations."""



class TestVehicleRoutes:
    def test_vehicles_requires_admin(self, authenticated_client):
        """Non-admin accessing /pojazdy gets 403."""
        response = authenticated_client.get("/pojazdy")
        assert response.status_code == 403

    def test_vehicles_requires_login(self, client):
        """Unauthenticated user accessing /pojazdy is redirected to login."""
        response = client.get("/pojazdy")
        assert response.status_code == 302
        assert "/login" in response.headers.get("Location", "")

    def test_delete_vehicle_requires_admin(self, authenticated_client):
        """Non-admin cannot delete a vehicle."""
        with authenticated_client.session_transaction() as sess:
            csrf = sess["_csrf_token"]

        response = authenticated_client.post(
            "/pojazdy/1/usun",
            data={"_csrf_token": csrf},
        )
        assert response.status_code == 403

    def test_edit_vehicle_requires_admin(self, authenticated_client):
        """Non-admin cannot access vehicle edit."""
        response = authenticated_client.get("/pojazdy/1/edytuj")
        assert response.status_code == 403


class TestUserRoutes:
    def test_users_requires_admin(self, authenticated_client):
        """Non-admin accessing /uzytkownicy gets 403."""
        response = authenticated_client.get("/uzytkownicy")
        assert response.status_code == 403

    def test_users_requires_login(self, client):
        """Unauthenticated user accessing /uzytkownicy is redirected to login."""
        response = client.get("/uzytkownicy")
        assert response.status_code == 302
        assert "/login" in response.headers.get("Location", "")
