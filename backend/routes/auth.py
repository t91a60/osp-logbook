"""Autoryzacja.

Bezpieczeństwo:
- B.2: dummy hash dla nieistniejącego użytkownika (Brak enum pewered out).
- B.3: regeneracja sesji po zalogowaniu (session.clear() + nowy token/start).
- B.7: lockout po N nieudanych próbach (licznik w cache, per-username).
- B.8: MFA/TOTP (pyotp) — krok 2 logowania + self-service /konto/2fa.
"""

import hmac
import logging
import secrets
from collections.abc import Mapping
from datetime import UTC, datetime
from typing import Any

import pyotp
from flask import Flask, flash, redirect, render_template, request, session, url_for
from flask.typing import ResponseReturnValue
from pyotp.totp import TOTP
from werkzeug.security import check_password_hash, generate_password_hash

from backend.db import get_cursor, get_db
from backend.helpers import login_required, session_fingerprint
from backend.infrastructure.cache.redis_cache import MISSING, UNAVAILABLE
from backend.services.audit_service import AuditService
from backend.services.cache_service import cache

logger = logging.getLogger(__name__)

_USER_SELECT = "id, username, password, display_name, is_admin, totp_secret, totp_enabled"
_DUMMY_PASSWORD_HASH = generate_password_hash(secrets.token_urlsafe(32))
_MFA_PENDING_TTL_SECONDS = 300


def _client_ip() -> str:
    return request.remote_addr or "unknown"


def _lockout_key(username: str, client_ip: str) -> str:
    # Per username+IP: a single source cannot lock the account for everyone.
    return f"login_fail:{username}:{client_ip}"


def _mark_mfa_pending(user: Mapping[str, Any]) -> None:
    session["mfa_pending_uid"] = user["id"]
    session["mfa_pending_username"] = user["username"]
    session["mfa_pending_at"] = datetime.now(UTC).isoformat()
    # Bind the challenge to the password generation that was verified, so a
    # reset between step 1 and step 2 cannot mint a session for the new hash.
    session["mfa_pending_key"] = session_fingerprint(user["password"])
    session.modified = True


def _clear_mfa_pending() -> None:
    for key in (
        "mfa_pending_uid",
        "mfa_pending_username",
        "mfa_pending_at",
        "mfa_pending_key",
    ):
        session.pop(key, None)
    session.modified = True


def _mfa_pending_expired(app: Flask) -> bool:
    """True when the password step is too old (or its timestamp is malformed)."""
    started = session.get("mfa_pending_at")
    if not started:
        # Starsza sesja bez znacznika: zachowujemy dotychczasowe zachowanie.
        return False
    try:
        started_at = datetime.fromisoformat(str(started))
    except (TypeError, ValueError):
        return True
    ttl = app.config.get("MFA_PENDING_TTL_SECONDS", _MFA_PENDING_TTL_SECONDS)
    return (datetime.now(UTC) - started_at).total_seconds() > ttl


def _is_locked_out(app: Flask, username: str, client_ip: str) -> bool:
    max_attempts = app.config.get("LOGIN_MAX_FAILED_ATTEMPTS", 5)
    key = _lockout_key(username, client_ip)
    try:
        value = cache.get_strict(key)
    except Exception:
        logger.warning("Lockout cache unavailable; failing closed for %s", username)
        return True
    if value is UNAVAILABLE:
        logger.warning("Lockout store unavailable; failing closed for %s", username)
        return True
    if value is MISSING:
        return False
    try:
        attempts = int(value)
    except (TypeError, ValueError):
        logger.warning("Lockout value invalid for %s; failing closed.", username)
        return True
    if attempts >= int(max_attempts):
        # Repair a counter that lost its TTL (INCR applied, EXPIRE timed out);
        # otherwise a restored Redis keeps the account locked forever.
        lockout_seconds = app.config.get("LOGIN_LOCKOUT_SECONDS", 900)
        cache.ensure_expiry(key, int(lockout_seconds))
        logger.warning("Login lockout active for %s from %s", username, client_ip)
        return True
    return False


def _record_failed_login(app: Flask, username: str, client_ip: str) -> None:
    lockout_seconds = app.config.get("LOGIN_LOCKOUT_SECONDS", 900)
    cache.increment(_lockout_key(username, client_ip), int(lockout_seconds))


def _totp_enabled_for(user: Mapping[str, Any]) -> bool:
    return bool(user.get("totp_enabled")) and bool(user.get("totp_secret"))


def _verify_totp(secret: str | None, code: str | None) -> bool:
    if not secret or not code:
        return False

    try:
        return bool(TOTP(secret).verify(code.strip(), valid_window=1))
    except Exception:
        return False


def _qr_data_uri(data: str) -> str:
    import base64

    import qrcode
    import qrcode.image.svg

    img = qrcode.make(data, image_factory=qrcode.image.svg.SvgPathImage)
    svg_bytes = img.to_string()
    return "data:image/svg+xml;base64," + base64.b64encode(svg_bytes).decode("ascii")


def _finalize_login(app: Flask, user: Mapping[str, Any]) -> None:
    """Ustanawia sesję po udanym logowaniu.

    B.3 — regeneracja sesji: ``session.clear()`` niszczy cały stary stan
    (w tym cookies wprowadzony przez atakującego przy session fixation),
    a następnie zapisujemy zupełnie nowe wartości z nowym ``_csrf_token``
    i ``session_started_at``. Dla sesji podpisywanych (cookie, Flask)
    nowa zawartość = nowy identyfikator sesji.
    """
    session.clear()
    session.modified = True
    session["user_id"] = user["id"]
    session["username"] = user["username"]
    session["display_name"] = user["display_name"]
    session["is_admin"] = bool(user["is_admin"])
    # Odcisk hasła: zmiana hasła lub usunięcie konta unieważnia tę sesję
    # (sprawdzane w login_required/admin_required).
    session["session_key"] = session_fingerprint(user["password"])
    session["_csrf_token"] = secrets.token_hex(32)
    session["session_started_at"] = datetime.now(UTC).isoformat()
    session.permanent = True


def register_routes(app: Flask) -> None:
    from app import get_limiter

    limiter = get_limiter()

    @app.route("/login", methods=["GET", "POST"], endpoint="login")
    @limiter.limit(
        "10 per minute; 30 per hour",
        methods=["POST"],
        error_message="Zbyt wiele prób logowania. Spróbuj za chwilę.",
    )
    def login() -> ResponseReturnValue:
        pending_uid = session.get("mfa_pending_uid")

        # 2. krok MFA: użytkownik podał hasło, teraz weryfikujemy kod TOTP.
        if request.method == "POST" and pending_uid and request.form.get("twofa_code"):
            if _mfa_pending_expired(app):
                _clear_mfa_pending()
                flash("Sesja logowania wygasła. Zaloguj się ponownie.", "error")
                return render_template("login.html")
            return _handle_mfa_step(app, pending_uid)

        if "user_id" in session:
            return redirect(url_for("dashboard"))

        if request.method == "GET":
            if pending_uid:
                if _mfa_pending_expired(app):
                    _clear_mfa_pending()
                    return render_template("login.html")
                conn = get_db()
                cur = get_cursor(conn)
                try:
                    cur.execute(f"SELECT {_USER_SELECT} FROM users WHERE id = %s", (pending_uid,))
                    user = cur.fetchone()
                finally:
                    cur.close()
                if user:
                    return render_template("login.html", mfa_step=user)
                _clear_mfa_pending()
            return render_template("login.html")

        # POST — pierwszy krok: login + hasło, z dummy hashem anty-enum.
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")

        conn = get_db()
        cur = get_cursor(conn)
        try:
            cur.execute(f"SELECT {_USER_SELECT} FROM users WHERE username = %s", (username,))
            user = cur.fetchone()
        finally:
            cur.close()

        # B.2 — Always call check_password_hash to prevent timing-based username
        # enumeration. Use a dummy hash when user doesn't exist.
        stored_hash = user["password"] if user else _DUMMY_PASSWORD_HASH
        password_ok = check_password_hash(stored_hash, password) and user is not None

        # B.7 — blokada sprawdzana przed przyznaniem dostępu, także przy błędnym
        # haśle: inaczej licznik rósłby, ale konto nigdy nie zostałoby
        # zablokowane (brute force ograniczałby wyłącznie rate limit IP).
        client_ip = _client_ip()
        if _is_locked_out(app, username, client_ip):
            # Ta sama odpowiedź publiczna jak dla błędnych danych: blokada nie
            # może ujawniać, że konto istnieje.
            flash("Nieprawidłowy login lub hasło.", "error")
            return render_template("login.html")

        if not password_ok:
            # Liczymy tylko dla istniejących userów — unikamy zanieczyszczenia
            # cache przez boty próbujące losowe loginy.
            if user is not None:
                _record_failed_login(app, username, client_ip)
            flash("Nieprawidłowy login lub hasło.", "error")
            return render_template("login.html")

        assert user is not None  # password_ok gwarantuje, że użytkownik istnieje

        cache.delete(_lockout_key(username, client_ip))

        if _totp_enabled_for(user):
            _mark_mfa_pending(user)
            return render_template("login.html", mfa_step=user)

        _finalize_login(app, user)
        return redirect(url_for("dashboard"))

    def _handle_mfa_step(app: Flask, pending_uid: int | str) -> ResponseReturnValue:
        code = request.form.get("twofa_code", "")
        conn = get_db()
        cur = get_cursor(conn)
        try:
            cur.execute(f"SELECT {_USER_SELECT} FROM users WHERE id = %s", (pending_uid,))
            user = cur.fetchone()
        finally:
            cur.close()

        if user is None:
            _clear_mfa_pending()
            flash("Sesja logowania wygasła. Zaloguj się ponownie.", "error")
            return render_template("login.html")

        pending_key = session.get("mfa_pending_key")
        if not pending_key or not hmac.compare_digest(
            str(pending_key), session_fingerprint(user["password"])
        ):
            _clear_mfa_pending()
            flash("Dane logowania zmieniły się. Zaloguj się ponownie.", "error")
            return render_template("login.html")

        username = user["username"]
        client_ip = _client_ip()

        if _is_locked_out(app, username, client_ip):
            flash("Zbyt wiele nieudanych prób logowania. Spróbuj za chwilę.", "error")
            return render_template("login.html", mfa_step=user)

        if not _totp_enabled_for(user):
            # 2FA wyłączone w trakcie logowania — kończymy normalnie.
            cache.delete(_lockout_key(username, client_ip))
            _finalize_login(app, user)
            return redirect(url_for("dashboard"))

        if _verify_totp(user["totp_secret"], code):
            cache.delete(_lockout_key(username, client_ip))
            _clear_mfa_pending()
            _finalize_login(app, user)
            return redirect(url_for("dashboard"))

        _record_failed_login(app, username, client_ip)
        flash("Nieprawidłowy kod weryfikacyjny.", "error")
        return render_template("login.html", mfa_step=user)

    @app.route("/logout", methods=["POST"], endpoint="logout")
    def logout() -> ResponseReturnValue:
        session.clear()
        return redirect(url_for("login"))

    @app.route("/konto/2fa", methods=["GET", "POST"], endpoint="two_fa")
    @login_required
    @limiter.limit("20 per minute")
    def two_fa() -> ResponseReturnValue:
        uid = session["user_id"]
        conn = get_db()
        cur = get_cursor(conn)
        try:
            cur.execute(f"SELECT {_USER_SELECT} FROM users WHERE id = %s", (uid,))
            user = cur.fetchone()
        finally:
            cur.close()

        if user is None:
            session.clear()
            return redirect(url_for("login"))

        totp_secret = user.get("totp_secret")
        totp_enabled = bool(user.get("totp_enabled"))

        if request.method == "POST":
            action = request.form.get("action")

            if action == "enable":
                code = request.form.get("twofa_code")
                if totp_secret and _verify_totp(totp_secret, code):
                    conn = get_db()
                    cur = get_cursor(conn)
                    try:
                        # Enable only the exact pending secret that was just verified:
                        # an administrator may have invalidated it in the meantime.
                        cur.execute(
                            "UPDATE users SET totp_enabled = TRUE"
                            " WHERE id = %s AND totp_secret = %s AND NOT totp_enabled",
                            (uid, totp_secret),
                        )
                        enabled_now = cur.rowcount == 1
                        if enabled_now:
                            conn.commit()
                        else:
                            conn.rollback()
                    finally:
                        cur.close()
                    if not enabled_now:
                        flash(
                            "Konfiguracja weryfikacji dwuetapowej zmieniła się lub została "
                            "unieważniona. Odśwież stronę i zeskanuj nowy kod.",
                            "error",
                        )
                        return redirect(url_for("two_fa"))
                    AuditService.log(
                        "Włączenie 2FA",
                        "Użytkownik",
                        f"Włączono MFA dla {user['username']}.",
                        user_id=uid,
                        username=user["username"],
                    )
                    flash("Weryfikacja dwuetapowa włączona.", "success")
                    return redirect(url_for("two_fa"))
                flash("Nieprawidłowy kod weryfikacyjny.", "error")
                return redirect(url_for("two_fa"))

            if action == "disable":
                password = request.form.get("password", "")
                totp_code = request.form.get("totp_code", "").strip()
                if check_password_hash(user["password"], password):
                    if not user.get("totp_secret") or not totp_code:
                        flash("Podaj kod weryfikacyjny z aplikacji.", "error")
                        return redirect(url_for("two_fa"))
                    if not _verify_totp(user["totp_secret"], totp_code):
                        flash("Nieprawidłowy kod weryfikacyjny.", "error")
                        return redirect(url_for("two_fa"))
                    conn = get_db()
                    cur = get_cursor(conn)
                    try:
                        cur.execute(
                            "UPDATE users SET totp_secret = NULL, totp_enabled = FALSE"
                            " WHERE id = %s",
                            (uid,),
                        )
                        conn.commit()
                    finally:
                        cur.close()
                    AuditService.log(
                        "Wyłączenie 2FA",
                        "Użytkownik",
                        f"Wyłączono MFA dla {user['username']}.",
                        user_id=uid,
                        username=user["username"],
                    )
                    flash("Weryfikacja dwuetapowa wyłączona.", "success")
                    return redirect(url_for("two_fa"))
                flash("Nieprawidłowe hasło.", "error")
                return redirect(url_for("two_fa"))

            return redirect(url_for("two_fa"))

        if totp_enabled:
            # An authenticated session alone must not reveal the second factor.
            return render_template("2fa.html", enabled=True)

        # GET — provide the secret only while enrollment is pending.
        if not totp_secret:
            totp_secret = pyotp.random_base32()
            conn = get_db()
            cur = get_cursor(conn)
            try:
                cur.execute("UPDATE users SET totp_secret = %s WHERE id = %s", (totp_secret, uid))
                conn.commit()
            finally:
                cur.close()

        assert totp_secret is not None  # wygenerowany powyżej w GET albo pobrany z DB
        issuer = app.config.get("TOTP_ISSUER", "OSP Logbook")
        otp_uri = TOTP(totp_secret).provisioning_uri(name=user["username"], issuer_name=issuer)
        return render_template(
            "2fa.html",
            otp_uri=otp_uri,
            otp_secret=totp_secret,
            qr_data_uri=_qr_data_uri(otp_uri),
            enabled=totp_enabled,
        )
