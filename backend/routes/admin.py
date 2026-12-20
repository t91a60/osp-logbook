from __future__ import annotations

import hashlib
import hmac
from typing import Any

from flask import (
    Flask,
    current_app,
    flash,
    redirect,
    render_template,
    request,
    session,
    url_for,
)
from flask.typing import ResponseReturnValue
from psycopg2 import IntegrityError
from werkzeug.security import generate_password_hash

from backend.application import UseCaseFactory
from backend.config import Config
from backend.db import get_cursor, get_db
from backend.domain.exceptions import ForbiddenError, NotFoundError
from backend.helpers import admin_required
from backend.services.audit_service import AuditService
from backend.services.cache_service import invalidate_prefix

MIN_PASSWORD_LEN = Config.PASSWORD_MIN_LENGTH


def enrollment_token(uid: int, totp_secret: str | None, totp_enabled: bool) -> str:
    """Opaque token bound to the 2FA enrollment an administrator is looking at.

    It is an HMAC of the current enrollment state, so the form never carries the
    secret itself, and it changes as soon as the factor is reset or re-enrolled.
    """
    key = str(current_app.secret_key or "").encode()
    message = f"2fa-reset:{uid}:{int(bool(totp_enabled))}:{totp_secret or ''}".encode()
    return hmac.new(key, message, hashlib.sha256).hexdigest()


def register_routes(app: Flask) -> None:
    from app import get_limiter

    limiter = get_limiter()

    # ── Vehicle CRUD (admin only) ─────────────────────────────────────────

    @app.route("/pojazdy", methods=["GET", "POST"], endpoint="vehicles")
    @admin_required
    @limiter.limit("30 per minute")
    def vehicles() -> ResponseReturnValue:
        vehicle_repo = UseCaseFactory.get_vehicle_repo()

        if request.method == "POST":
            from backend.schemas import VehicleForm

            form = VehicleForm.from_form(request.form)
            errors = form.validate()
            if errors:
                for e in errors:
                    flash(e, "error")
                return redirect(url_for("vehicles"))
            try:
                vehicle_repo.add(
                    name=form.name,
                    plate=form.plate,
                    type_=form.type_,
                )
                invalidate_prefix("vehicles:")
                invalidate_prefix("dashboard:")
                AuditService.log(
                    "Dodanie",
                    "Pojazd",
                    f"Nazwa: {form.name}",
                    user_id=session.get("user_id"),
                    username=session.get("username"),
                )
                flash("Pojazd dodany.", "success")
            except IntegrityError:
                flash("Nie udało się dodać pojazdu. Sprawdź dane.", "error")
            return redirect(url_for("vehicles"))

        vlist = vehicle_repo.get_all()
        return render_template("vehicles.html", vehicles=vlist)

    @app.route("/pojazdy/<int:vid>/toggle", methods=["POST"], endpoint="toggle_vehicle")
    @admin_required
    def toggle_vehicle_view(vid: int) -> ResponseReturnValue:
        vehicle_repo = UseCaseFactory.get_vehicle_repo()
        vehicle = vehicle_repo.get_by_id(vid)
        if not vehicle:
            flash("Pojazd nie istnieje.", "error")
            return redirect(url_for("vehicles"))

        if vehicle.get("active", True):
            # Retire the vehicle
            try:
                vehicle_repo.retire(vid)
                invalidate_prefix("vehicles:")
                invalidate_prefix("dashboard:")
                AuditService.log(
                    "Wycofanie",
                    "Pojazd",
                    f"Wycofano pojazd ID: {vid}",
                    user_id=session.get("user_id"),
                    username=session.get("username"),
                )
                flash("Pojazd wycofany.", "success")
            except NotFoundError:
                flash("Pojazd nie istnieje.", "error")
            except ForbiddenError as exc:
                flash(str(exc), "error")
        else:
            # Restore the vehicle
            try:
                vehicle_repo.restore(vid)
                invalidate_prefix("vehicles:")
                invalidate_prefix("dashboard:")
                AuditService.log(
                    "Przywrócenie",
                    "Pojazd",
                    f"Przywrócono pojazd ID: {vid}",
                    user_id=session.get("user_id"),
                    username=session.get("username"),
                )
                flash("Pojazd przywrócony.", "success")
            except NotFoundError:
                flash("Pojazd nie istnieje.", "error")

        return redirect(url_for("vehicles"))

    @app.route("/pojazdy/<int:vid>/usun", methods=["POST"], endpoint="delete_vehicle")
    @admin_required
    @limiter.limit("30 per minute")
    def delete_vehicle(vid: int) -> ResponseReturnValue:
        vehicle_repo = UseCaseFactory.get_vehicle_repo()
        try:
            vehicle_repo.delete(vid)
            invalidate_prefix("vehicles:")
            invalidate_prefix("dashboard:")
            AuditService.log(
                "Usunięcie",
                "Pojazd",
                f"Usunięto pojazd ID: {vid}",
                user_id=session.get("user_id"),
                username=session.get("username"),
            )
            flash("Pojazd usunięty.", "success")
        except NotFoundError:
            flash("Pojazd nie istnieje.", "error")
        except ForbiddenError as exc:
            flash(str(exc), "error")
        return redirect(url_for("vehicles"))

    @app.route("/pojazdy/<int:vid>/edytuj", methods=["GET", "POST"], endpoint="edit_vehicle")
    @admin_required
    @limiter.limit("30 per minute")
    def edit_vehicle(vid: int) -> ResponseReturnValue:
        vehicle_repo = UseCaseFactory.get_vehicle_repo()
        vehicle = vehicle_repo.get_by_id(vid)
        if not vehicle:
            flash("Pojazd nie istnieje.", "error")
            return redirect(url_for("vehicles"))

        if request.method == "POST":
            from backend.schemas import VehicleForm

            form = VehicleForm.from_form(request.form)
            errors = form.validate()
            if errors:
                for e in errors:
                    flash(e, "error")
            else:
                try:
                    vehicle_repo.update(
                        vid=vid,
                        name=form.name,
                        plate=form.plate,
                        type_=form.type_,
                    )
                    invalidate_prefix("vehicles:")
                    invalidate_prefix("dashboard:")
                    AuditService.log(
                        "Edycja",
                        "Pojazd",
                        f"ID: {vid}, Nazwa: {form.name}",
                        user_id=session.get("user_id"),
                        username=session.get("username"),
                    )
                    flash("Pojazd zaktualizowany.", "success")
                    return redirect(url_for("vehicles"))
                except NotFoundError:
                    flash("Pojazd nie istnieje.", "error")

        return render_template("vehicle_edit.html", vehicle=vehicle)

    # ── User management (admin only — raw SQL, no UserRepository yet) ─────

    @app.route("/uzytkownicy", methods=["GET", "POST"], endpoint="users")
    @admin_required
    def users() -> ResponseReturnValue:
        conn = get_db()
        cur = get_cursor(conn)
        try:
            if request.method == "POST":
                action = request.form.get("action")
                if action == "add":
                    from backend.schemas import UserAddForm

                    form = UserAddForm.from_form(request.form)
                    errors = form.validate()
                    if errors:
                        for e in errors:
                            flash(e, "error")
                    else:
                        try:
                            cur.execute(
                                "INSERT INTO users (username, password, display_name, is_admin) "
                                "VALUES (%s, %s, %s, %s)",
                                (
                                    form.username,
                                    generate_password_hash(form.password),
                                    form.display_name,
                                    form.is_admin,
                                ),
                            )
                            AuditService.log(
                                "Dodanie",
                                "Użytkownik",
                                f"Dodano użytkownika {form.username}.",
                                user_id=session.get("user_id"),
                                username=session.get("username"),
                                cur=cur,
                            )
                            conn.commit()
                            flash("Użytkownik dodany.", "success")
                        except IntegrityError:
                            conn.rollback()
                            flash("Login już istnieje.", "error")
                elif action == "change_pw":
                    from backend.schemas import UserChangePasswordForm

                    form = UserChangePasswordForm.from_form(request.form)
                    errors = form.validate()
                    if errors:
                        for e in errors:
                            flash(e, "error")
                    else:
                        # One canonical integer ID drives the UPDATE, the audit
                        # entry and the session revocation.
                        try:
                            uid_int = int(form.uid)
                        except (TypeError, ValueError):
                            uid_int = 0
                        if uid_int <= 0:
                            flash("Nieprawidłowe ID użytkownika.", "error")
                            return redirect(url_for("users"))
                        cur.execute(
                            "UPDATE users SET password = %s WHERE id = %s RETURNING username",
                            (generate_password_hash(form.new_password), uid_int),
                        )
                        target = cur.fetchone()
                        if not target:
                            conn.rollback()
                            flash("Użytkownik nie istnieje.", "error")
                        else:
                            AuditService.log(
                                "Zmiana hasła",
                                "Użytkownik",
                                f"Zmieniono hasło użytkownika {target['username']} (ID {uid_int}).",
                                user_id=session.get("user_id"),
                                username=session.get("username"),
                                cur=cur,
                            )
                            conn.commit()
                            flash("Hasło zmienione.", "success")
                elif action == "reset_2fa":
                    uid = request.form.get("uid")
                    try:
                        uid_int = int(uid) if uid else 0
                    except (TypeError, ValueError):
                        uid_int = 0
                    if uid_int <= 0:
                        flash("Nieprawidłowe ID użytkownika.", "error")
                        return redirect(url_for("users"))

                    # FOR UPDATE: the check and the reset see the same enrollment.
                    cur.execute(
                        "SELECT username, totp_secret, totp_enabled FROM users"
                        " WHERE id = %s FOR UPDATE",
                        (uid_int,),
                    )
                    target = cur.fetchone()
                    if not target:
                        conn.rollback()
                        flash("Użytkownik nie istnieje.", "error")
                        return redirect(url_for("users"))

                    submitted = request.form.get("enrollment_token", "")
                    expected = enrollment_token(
                        uid_int, target.get("totp_secret"), bool(target.get("totp_enabled"))
                    )
                    # Compare bytes: compare_digest raises TypeError on non-ASCII str.
                    if not hmac.compare_digest(submitted.encode(), expected.encode()):
                        conn.rollback()
                        flash(
                            "Stan weryfikacji dwuetapowej tego konta zmienił się. "
                            "Odśwież stronę i potwierdź reset jeszcze raz.",
                            "error",
                        )
                        return redirect(url_for("users"))

                    cur.execute(
                        "UPDATE users SET totp_secret = NULL, totp_enabled = FALSE WHERE id = %s",
                        (uid_int,),
                    )
                    conn.commit()
                    AuditService.log(
                        "Reset 2FA",
                        "Użytkownik",
                        f"Zresetowano MFA dla {target['username']} (ID {uid_int}).",
                        user_id=session.get("user_id"),
                        username=session.get("username"),
                    )
                    flash("Weryfikacja dwuetapowa została zresetowana.", "success")
                    return redirect(url_for("users"))
                elif action == "delete":
                    uid = request.form.get("uid")
                    if not uid:
                        flash("Brak ID użytkownika.", "error")
                        return redirect(url_for("users"))

                    try:
                        uid_int = int(uid)
                    except (TypeError, ValueError):
                        flash("Nieprawidłowe ID użytkownika.", "error")
                        return redirect(url_for("users"))

                    if uid_int == session.get("user_id"):
                        flash("Nie możesz usunąć własnego konta.", "error")
                        return redirect(url_for("users"))

                    cur.execute(
                        "SELECT id, username, is_admin FROM users WHERE id = %s", (uid_int,)
                    )
                    target = cur.fetchone()
                    if not target:
                        flash("Użytkownik nie istnieje.", "error")
                        return redirect(url_for("users"))

                    if target.get("is_admin"):
                        cur.execute(
                            "SELECT COUNT(*) AS count FROM users "
                            "WHERE is_admin = TRUE AND id <> %s",
                            (uid_int,),
                        )
                        admin_count_row = cur.fetchone()
                        remaining_admins = admin_count_row["count"] if admin_count_row else 0
                        if remaining_admins <= 0:
                            flash("Nie można usunąć ostatniego administratora.", "error")
                            return redirect(url_for("users"))

                    # Audit and success come from the row DELETE actually
                    # removed: a concurrent deletion must not log a second,
                    # misleading "deleted" entry.
                    cur.execute(
                        "DELETE FROM users WHERE id = %s RETURNING username",
                        (uid_int,),
                    )
                    deleted = cur.fetchone()
                    if not deleted:
                        conn.rollback()
                        flash("Użytkownik nie istnieje.", "error")
                        return redirect(url_for("users"))
                    AuditService.log(
                        "Usunięcie",
                        "Użytkownik",
                        f"Usunięto użytkownika {deleted['username']} (ID {uid_int}).",
                        user_id=session.get("user_id"),
                        username=session.get("username"),
                        cur=cur,
                    )
                    conn.commit()
                    flash("Użytkownik usunięty.", "success")
                return redirect(url_for("users"))

            cur.execute(
                "SELECT id, username, display_name, is_admin, totp_enabled, totp_secret"
                " FROM users ORDER BY display_name"
            )
            all_users: list[dict[str, Any]] = []
            for row in cur.fetchall():
                user = dict(row)
                # The secret stays server-side; the page only gets a bound token.
                secret = user.pop("totp_secret", None)
                user["enrollment_token"] = enrollment_token(
                    int(user["id"]), secret, bool(user.get("totp_enabled"))
                )
                # A secret that was issued but never confirmed can be invalidated too.
                user["totp_pending"] = bool(secret) and not user.get("totp_enabled")
                all_users.append(user)
        finally:
            cur.close()
        return render_template("users.html", users=all_users, password_min_length=MIN_PASSWORD_LEN)
