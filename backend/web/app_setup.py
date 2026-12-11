from __future__ import annotations

import hashlib
import hmac
import os
import secrets
from datetime import UTC, datetime
from typing import Any

from flask import (
    Flask,
    current_app,
    flash,
    g,
    jsonify,
    make_response,
    redirect,
    render_template,
    request,
    session,
    url_for,
)
from werkzeug.exceptions import HTTPException

from backend.domain.exceptions import ForbiddenError, NotFoundError, ValidationError
from backend.helpers import format_size


def configure_session_security(app: Flask) -> None:
    if app.config.get("USE_HTTPS"):
        app.config["SESSION_COOKIE_SECURE"] = True
    app.config.setdefault("SESSION_COOKIE_NAME", "osp_logbook_session")
    app.config.setdefault("SESSION_COOKIE_HTTPONLY", True)
    app.config.setdefault("SESSION_COOKIE_SAMESITE", "Lax")


def _is_json_request() -> bool:
    if request.path.startswith("/api/") or request.is_json:
        return True
    accept = (request.headers.get("Accept") or "").lower()
    xrw = (request.headers.get("X-Requested-With") or "").lower()
    return "application/json" in accept or xrw == "xmlhttprequest"


def _csrf_failure_response() -> Any:
    message = "Sesja wygasła lub token CSRF jest niepoprawny. Odśwież stronę i spróbuj ponownie."
    if _is_json_request():
        return jsonify({"success": False, "message": message, "code": "csrf_invalid"}), 403

    flash(message, "error")
    if "user_id" in session:
        return redirect(url_for("dashboard"))
    return redirect(url_for("login"))


def register_request_guards(app: Flask) -> None:
    def expired_session() -> Any:
        session.clear()
        if _is_json_request():
            return jsonify(success=False, message="Sesja wygasła. Zaloguj się ponownie."), 401
        flash("Sesja wygasła. Zaloguj się ponownie.", "error")
        return redirect(url_for("login"))

    @app.before_request
    def csrf_protect() -> Any:
        g.csp_nonce = secrets.token_urlsafe(16)
        mutating = request.method in {"POST", "PUT", "PATCH", "DELETE"}
        if request.path.startswith("/api/") and mutating and not session.get("user_id"):
            return jsonify(success=False, message="Zaloguj się ponownie."), 401
        if request.endpoint not in {"login", "logout", "health", "static"}:
            last_seen = session.get("session_started_at")
            if "user_id" in session and last_seen:
                try:
                    started_at = datetime.fromisoformat(last_seen)
                    lifetime = app.config.get("PERMANENT_SESSION_LIFETIME")
                    ttl_seconds = lifetime.total_seconds() if lifetime else 8 * 3600
                    age_seconds = (datetime.now(UTC) - started_at).total_seconds()
                    if age_seconds > ttl_seconds:
                        return expired_session()
                except (TypeError, ValueError):
                    return expired_session()

        if mutating:
            token = session.get("_csrf_token")
            if request.is_json:
                req_token = request.headers.get("X-CSRFToken")
            else:
                req_token = (
                    request.form.get("_csrf_token")
                    or request.form.get("csrf_token")
                    or request.headers.get("X-CSRFToken")
                    or request.headers.get("X-CSRF-Token")
                    or request.headers.get("X-XSRF-TOKEN")
                )

            if not token or not req_token:
                return _csrf_failure_response()

            if not hmac.compare_digest(str(token).encode(), str(req_token).encode()):
                return _csrf_failure_response()

        actor = request.headers.get("X-OSP-Actor")
        if actor is not None and (not actor or actor != str(session.get("user_id") or "")):
            return jsonify(success=False, message="Zmieniono konto. Odśwież stronę."), 403

    @app.get("/api/session", endpoint="api_session")
    def api_session() -> Any:
        user_id = session.get("user_id")
        if not user_id:
            return jsonify(success=False, message="Zaloguj się ponownie."), 401
        if "_csrf_token" not in session:
            session["_csrf_token"] = secrets.token_hex(32)
        return jsonify(user_id=str(user_id), csrf_token=session["_csrf_token"])


def static_revision(app: Flask) -> str:
    """One revision for the worker and all files it may cache."""
    root = app.static_folder or os.path.join(app.root_path, "static")
    digest = hashlib.sha256()
    for directory, dirs, files in os.walk(root):
        dirs.sort()
        for filename in sorted(files):
            path = os.path.join(directory, filename)
            digest.update(os.path.relpath(path, root).encode())
            with open(path, "rb") as asset:
                digest.update(hashlib.file_digest(asset, "sha256").digest())
    return digest.hexdigest()[:16]


def register_context_processors(app: Flask) -> None:
    static_root = os.path.realpath(app.static_folder or "")
    app.config["OSP_ASSET_REVISION"] = static_revision(app)

    @app.context_processor
    def inject_csrf_token() -> dict[str, Any]:
        def generate_csrf_token() -> str:
            if "_csrf_token" not in session:
                session["_csrf_token"] = secrets.token_hex(32)
            return session["_csrf_token"]

        def asset_url(filename: str) -> str:
            filepath = os.path.realpath(os.path.join(static_root, filename))
            if not filepath.startswith(static_root + os.sep):
                return url_for("static", filename=filename)
            return url_for("static", filename=filename, v=app.config["OSP_ASSET_REVISION"])

        def sw_url() -> str:
            return url_for("sw", v=app.config["OSP_ASSET_REVISION"])

        def csp_nonce() -> str:
            return getattr(g, "csp_nonce", "")

        return dict(
            csrf_token=generate_csrf_token,
            asset_url=asset_url,
            sw_url=sw_url,
            csp_nonce=csp_nonce,
        )


def register_security_headers(app: Flask) -> None:
    @app.after_request
    def add_security_headers(response: Any) -> Any:
        nonce = getattr(g, "csp_nonce", "")
        script_src = "script-src 'self'"
        if nonce:
            script_src = f"{script_src} 'nonce-{nonce}'"

        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        if app.config.get("USE_HTTPS"):
            response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
        response.headers["Permissions-Policy"] = "geolocation=(), microphone=(), camera=()"
        # style-src musi dopuszczać style inline: szablony (m.in. wydruk raportu)
        # używają atrybutów style="...". Skrypty pozostają pod nonce.
        response.headers["Content-Security-Policy"] = (
            f"default-src 'self'; {script_src}; "
            "style-src 'self' 'unsafe-inline'; img-src 'self' data:; connect-src 'self'; "
            "base-uri 'self'; frame-ancestors 'none';"
        )
        try:
            max_age = int(app.config.get("SEND_FILE_MAX_AGE_DEFAULT", 0))
        except Exception:
            max_age = 0

        if (
            request.endpoint == "static"
            and request.args.get("v") == app.config["OSP_ASSET_REVISION"]
            and response.status_code in (200, 304)
            and not app.debug
            and max_age > 0
        ):
            response.headers["Cache-Control"] = f"public, max-age={max_age}, immutable"
        elif request.endpoint == "static":
            response.headers["Cache-Control"] = "no-cache"
        else:
            response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
            response.headers["Pragma"] = "no-cache"
            response.headers["Expires"] = "0"
        return response


def register_error_handlers(app: Flask) -> None:
    @app.errorhandler(ValidationError)
    def handle_validation(error: Any) -> Any:
        if request.path.startswith("/api/"):
            return jsonify({"success": False, "message": str(error)}), 400
        flash(str(error), "error")
        return redirect(url_for("dashboard")), 302

    @app.errorhandler(NotFoundError)
    def handle_not_found(error: Any) -> Any:
        if request.path.startswith("/api/"):
            return jsonify({"success": False, "message": str(error)}), 404
        flash(str(error), "error")
        return redirect(url_for("dashboard")), 302

    @app.errorhandler(ForbiddenError)
    def handle_forbidden(error: Any) -> Any:
        if request.path.startswith("/api/"):
            # Stable code so the offline queue can tell a permanent refusal
            # from retryable 403s (CSRF, account change).
            return jsonify({"success": False, "message": str(error), "code": "forbidden"}), 403
        flash(str(error), "error")
        return redirect(url_for("dashboard")), 302

    @app.errorhandler(Exception)
    def handle_unexpected_error(error: Any) -> Any:
        if isinstance(error, HTTPException):
            return _render_http_error(error)
        app.logger.exception("Unhandled application error")
        if request.path.startswith("/api/"):
            return jsonify({"ok": False, "error": "Internal server error"}), 500
        return render_template(
            "error.html",
            title="Błąd serwera",
            message="Wystąpił nieoczekiwany błąd. Spróbuj ponownie.",
        ), 500


# Polish copy for the HTTP errors a browser user can actually hit. API clients
# keep Werkzeug's default responses (status codes are part of their contract).
_HTTP_ERROR_COPY: dict[int, tuple[str, str]] = {
    400: ("Nieprawidłowe żądanie", "Nie udało się przetworzyć formularza. Sprawdź dane."),
    401: ("Wymagane logowanie", "Zaloguj się, aby kontynuować."),
    403: ("Brak dostępu", "Nie masz uprawnień do tej strony."),
    404: ("Nie znaleziono strony", "Ta strona nie istnieje albo została przeniesiona."),
    405: ("Niedozwolona operacja", "Tej strony nie można otworzyć w ten sposób."),
    413: ("Plik jest za duży", "Przesłany plik przekracza dozwolony rozmiar."),
    429: ("Zbyt wiele prób", "Odczekaj chwilę i spróbuj ponownie."),
    503: ("Usługa chwilowo niedostępna", "Spróbuj ponownie za chwilę."),
}


def _render_http_error(error: HTTPException) -> Any:
    code = error.code or 500
    if code == 413 and request.path.startswith("/api/"):
        # A request over MAX_CONTENT_LENGTH never reaches the view; answer in the
        # API's own JSON shape so the page can show the reason.
        cap = current_app.config.get("MAX_CONTENT_LENGTH")
        limit = f" (limit żądania: {format_size(int(cap))})" if cap else ""
        return (
            jsonify(
                {
                    "success": False,
                    "message": f"Przesłane dane są za duże{limit}.",
                    "code": "payload_too_large",
                }
            ),
            413,
        )
    if code < 400 or request.path.startswith("/api/"):
        return error
    title, default_message = _HTTP_ERROR_COPY.get(code, ("Błąd", "Wystąpił błąd."))
    message = default_message
    description = error.description or ""
    # Views pass Polish, user-facing descriptions to abort(); Werkzeug's
    # stock English descriptions are replaced by the copy above.
    if description and type(error).description != description:
        message = description
    response = make_response(
        render_template("error.html", title=title, message=message, code=code), code
    )
    for name, value in error.get_headers():
        if name.lower() != "content-type":
            response.headers[name] = value
    return response
