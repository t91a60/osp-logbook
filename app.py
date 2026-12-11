from __future__ import annotations

import os
import threading
from pathlib import Path

from flask import Flask
from flask_compress import Compress
from flask_limiter import Limiter
from flask_limiter.util import get_remote_address
from werkzeug.middleware.proxy_fix import ProxyFix

from backend.bootstrap import ensure_bootstrap_admin
from backend.config import get_config, production_mode
from backend.db import check_db_health, register_db
from backend.web import (
    configure_session_security,
    register_context_processors,
    register_error_handlers,
    register_request_guards,
    register_security_headers,
)

_limiter: Limiter | None = None
# Templates/static ship inside the backend package so installed builds find them.
_PACKAGE_ROOT = Path(__file__).resolve().parent / "backend"


def get_limiter() -> Limiter:
    """Return the application-wide Limiter instance.

    Routes call ``get_limiter()`` instead of importing ``limiter`` directly,
    avoiding circular imports and the fragile module-level overwrite pattern.
    Storage is bound per app in ``create_app`` from the validated
    ``RATELIMIT_STORAGE_URI``, so every app initializes the same singleton
    with the URI it actually checked.
    """
    global _limiter
    if _limiter is None:
        _limiter = Limiter(
            key_func=get_remote_address,
            default_limits=[],
        )
    return _limiter


def create_app(config_class: object = None) -> Flask:
    if config_class is None:
        config_class = get_config()

    app = Flask(
        __name__,
        template_folder=str(_PACKAGE_ROOT / "templates"),
        static_folder=str(_PACKAGE_ROOT / "static"),
    )
    app.config.from_object(config_class)
    Compress(app)
    if not app.config.get("SECRET_KEY"):
        raise RuntimeError("SECRET_KEY environment variable is not set.")
    if not app.config.get("DATABASE_URL"):
        raise RuntimeError("DATABASE_URL environment variable is not set.")

    is_production = production_mode()
    ratelimit_storage_uri = (os.environ.get("RATELIMIT_STORAGE_URI") or "").strip()
    if is_production:
        if not ratelimit_storage_uri:
            raise RuntimeError(
                "RATELIMIT_STORAGE_URI environment variable is required in production."
            )
        if not ratelimit_storage_uri.startswith(("redis://", "rediss://", "redis+unix://")):
            raise RuntimeError("RATELIMIT_STORAGE_URI must use Redis backend in production.")
        secret_key = app.config["SECRET_KEY"]
        if not isinstance(secret_key, str) or len(secret_key) < 32:
            raise RuntimeError("SECRET_KEY requires at least 32 random characters in production.")
        bootstrap_password = os.environ.get("BOOTSTRAP_ADMIN_PASSWORD", "")
        if bootstrap_password and len(bootstrap_password.strip()) < 16:
            raise RuntimeError("BOOTSTRAP_ADMIN_PASSWORD requires at least 16 characters.")
        app.config.update(DEBUG=False, USE_HTTPS=True, MAX_CONTENT_LENGTH=2 * 1024 * 1024)

    if os.environ.get("OSP_TRUST_PROXY") == "1":
        app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1)

    # Bind the singleton to the URI validated above: init_app rebuilds its
    # storage from this config, while the limits already registered by route
    # decorators stay on the same limiter instance.
    app.config["RATELIMIT_STORAGE_URI"] = ratelimit_storage_uri or "memory://"

    # Reuse the process-wide limiter: modules that decorate routes at import
    # time (equipment blueprint) must never hold a stale instance.
    get_limiter().init_app(app)
    configure_session_security(app)
    register_request_guards(app)
    register_context_processors(app)
    register_security_headers(app)
    register_error_handlers(app)

    register_db(app)
    ensure_bootstrap_admin(app)

    @app.route("/health", endpoint="health")
    def health() -> tuple[str, int]:
        if check_db_health():
            return "OK", 200
        return "DB ERROR", 500

    from backend.routes import admin, api, auth, fuel, logs, main, maintenance, report, trips

    auth.register_routes(app)
    main.register_routes(app)
    trips.register_routes(app)
    fuel.register_routes(app)
    maintenance.register_routes(app)
    admin.register_routes(app)
    report.register_routes(app)
    api.register_routes(app)
    app.register_blueprint(logs.logs_bp)

    from backend.routes.equipment import equipment_bp
    from backend.routes.more import more_bp

    app.register_blueprint(equipment_bp)
    app.register_blueprint(more_bp)

    return app


_app_lock = threading.Lock()


def __getattr__(name: str) -> Flask:
    """Build the module-level app on first access, never at import time.

    Importing ``app`` must stay free of startup work, so the WSGI application
    lives in ``wsgi.py``. Legacy importers (``from app import app``, Gunicorn's
    ``app:app``) are still served here, lazily, until their entrypoints move to
    ``wsgi:app``. The instance is cached so every access returns the same app.
    """
    if name != "app":
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    global app
    with _app_lock:
        # Re-check under the lock: another thread may have built it meanwhile.
        if "app" not in globals():
            app = create_app()
    return app


if __name__ == "__main__":
    if production_mode():
        raise SystemExit("Use Gunicorn to run OSP Logbook in production.")

    # Use the canonical "app" module, not this "__main__" copy: route modules do
    # "from app import get_limiter", so the factory must initialize that
    # module's limiter or the login rate limit is silently skipped.
    import app as canonical_app

    app = canonical_app.app
    port = int(os.environ.get("PORT", 5000))
    host = os.environ.get("OSP_DEV_HOST", "127.0.0.1")
    use_https = app.config.get("USE_HTTPS", False)
    debug = app.config.get("DEBUG", True)

    if use_https:
        cert_path = os.environ.get("OSP_SSL_CERT", "cert.pem")
        key_path = os.environ.get("OSP_SSL_KEY", "key.pem")
        if os.path.exists(cert_path) and os.path.exists(key_path):
            print(f"\n  OSP Logbook dziala na https://{host}:{port}")
            app.run(host=host, port=port, debug=False, ssl_context=(cert_path, key_path))
        else:
            print(
                "\n  HTTPS wlaczone, ale brak plikow cert.pem/key.pem "
                "– uruchamiam certyfikat ad-hoc."
            )
            app.run(host=host, port=port, debug=False, ssl_context="adhoc")
    else:
        print(f"\n  OSP Logbook dziala na http://{host}:{port} (DEBUG={debug})")
        app.run(host=host, port=port, debug=debug)
