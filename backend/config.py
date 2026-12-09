import os
from datetime import timedelta


class Config:
    SECRET_KEY: str | None = os.environ.get("SECRET_KEY")
    DATABASE_URL: str | None = os.environ.get("DATABASE_URL")

    DEBUG: bool = False
    USE_HTTPS: bool = os.environ.get("OSP_USE_HTTPS", "0") == "1"
    SESSION_COOKIE_NAME: str = os.environ.get("SESSION_COOKIE_NAME", "osp_logbook_session")
    SESSION_COOKIE_HTTPONLY: bool = True
    SESSION_COOKIE_SAMESITE: str = "Lax"
    SESSION_COOKIE_SECURE: bool = USE_HTTPS
    SESSION_COOKIE_PATH: str = "/"
    SESSION_REFRESH_EACH_REQUEST: bool = True
    PERMANENT_SESSION_LIFETIME = timedelta(hours=8)
    TEMPLATES_AUTO_RELOAD: bool = os.environ.get("FLASK_ENV", "").lower() == "development"
    # Default cache age for static files: 1 year (in seconds)
    SEND_FILE_MAX_AGE_DEFAULT: int = 31536000

    # ── Login hardening (B.7) ─────────────────────────────────────────────
    # Lockout: po N nieudanych próbach logowania konto jest blokowane na
    # LOGIN_LOCKOUT_SECONDS. Licznik żyje w cache (Redis w prod, in-memory lokalnie).
    LOGIN_MAX_FAILED_ATTEMPTS: int = int(os.environ.get("LOGIN_MAX_FAILED_ATTEMPTS", "5"))
    LOGIN_LOCKOUT_SECONDS: int = int(os.environ.get("LOGIN_LOCKOUT_SECONDS", "900"))

    # ── MFA / TOTP (B.8) ──────────────────────────────────────────────────
    TOTP_ISSUER: str = os.environ.get("TOTP_ISSUER", "OSP Logbook")

    # ── Password policy (T8) ──────────────────────────────────────────────
    # Minimalna długość hasła dla kont tworzonych/zmienianych w panelu admina.
    PASSWORD_MIN_LENGTH: int = 12

    if USE_HTTPS:
        PREFERRED_URL_SCHEME: str = "https"


class DevelopmentConfig(Config):
    DEBUG: bool = True


class ProductionConfig(Config):
    DEBUG: bool = False
    SESSION_COOKIE_SECURE: bool = True
    SESSION_COOKIE_HTTPONLY: bool = True
    SESSION_COOKIE_SAMESITE: str = "Lax"

    # Future SQLAlchemy reference for Neon idle/stale-connection behavior.
    # The active runtime uses psycopg2 pool handling in backend/db.py.
    SQLALCHEMY_ENGINE_OPTIONS = {
        "pool_pre_ping": True,
        "pool_recycle": 300,
    }


def production_mode() -> bool:
    # Either supported launch flag makes startup fail closed.
    return any(os.environ.get(key, "").strip().lower() == "production"
               for key in ("APP_ENV", "FLASK_ENV"))


def get_config() -> type[Config]:
    return ProductionConfig if production_mode() else DevelopmentConfig
