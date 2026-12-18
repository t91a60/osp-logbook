import hashlib
import hmac
import math
import re
from collections.abc import Callable
from datetime import date, datetime, timedelta
from functools import wraps
from typing import Any

from flask import abort, redirect, session, url_for


def session_fingerprint(password_hash: Any) -> str:
    """Fingerprint of the password hash carried by the session.

    A password change alters the hash, so every older signed cookie stops
    matching; a deleted account simply has no row left to match.
    """
    return hashlib.sha256(str(password_hash or "").encode()).hexdigest()


def _load_session_key_from_db(user_id: Any) -> str | None:
    from backend.db import get_cursor, get_db

    conn = get_db()
    cur = get_cursor(conn)
    try:
        cur.execute("SELECT password FROM users WHERE id = %s", (user_id,))
        row = cur.fetchone()
        return session_fingerprint(row["password"]) if row else None
    finally:
        cur.close()


def _session_status(user_id: Any, session_key: Any) -> bool | None:
    """True = revoked, False = valid, None = cannot verify right now.

    PostgreSQL is the authority, and a positive result is deliberately never
    cached: that is what makes a failed cache invalidation harmless. Any cache
    would have to be keyed by a durable version that both the committed
    mutation and the reader consult, and the users row already is that version.
    """
    if not session_key:
        # Cookie issued before fingerprinting existed: force reauthentication
        # instead of letting it pass unchecked. Synthetic/legacy sessions with
        # no start timestamp keep the old behavior.
        return bool(session.get("session_started_at"))
    try:
        current = _load_session_key_from_db(user_id)
    except Exception:
        return None
    if current is None:
        return True  # account no longer exists
    return not hmac.compare_digest(str(session_key), str(current))


def _enforce_session_validity() -> Any:
    """Return None when valid, redirect when revoked, abort when unverifiable."""
    status = _session_status(session["user_id"], session.get("session_key"))
    if status is False:
        return None
    if status is True:
        session.clear()
        return redirect(url_for("login"))
    # DB unavailable: deny this request, but keep the signed cookie so the
    # user is not forced to sign in again once PostgreSQL recovers.
    abort(503, description="Nie można zweryfikować sesji. Spróbuj ponownie.")


def login_required[**P](f: Callable[P, Any]) -> Callable[P, Any]:
    @wraps(f)
    def decorated(*args: P.args, **kwargs: P.kwargs) -> Any:
        if "user_id" not in session:
            return redirect(url_for("login"))
        revoked = _enforce_session_validity()
        if revoked is not None:
            return revoked
        return f(*args, **kwargs)

    return decorated


def is_current_user_admin() -> bool:
    """Confirm the current role from DB; session flags never grant authority."""
    if "user_id" not in session:
        session.pop("is_admin", None)
        return False
    from backend.db import get_cursor, get_db

    try:
        conn = get_db()
        cur = get_cursor(conn)
        try:
            cur.execute("SELECT is_admin FROM users WHERE id = %s", (session["user_id"],))
            row = cur.fetchone()
        finally:
            cur.close()
        verified = bool(row) and row.get("is_admin") is True
    except Exception:
        verified = False
    if verified:
        session["is_admin"] = True
    else:
        session.pop("is_admin", None)
    return verified


def admin_required[**P](f: Callable[P, Any]) -> Callable[P, Any]:
    """Require login and a freshly verified administrator role."""

    @wraps(f)
    def decorated(*args: P.args, **kwargs: P.kwargs) -> Any:
        if "user_id" not in session:
            return redirect(url_for("login"))
        revoked = _enforce_session_validity()
        if revoked is not None:
            return revoked
        if not is_current_user_admin():
            abort(403)
        return f(*args, **kwargs)

    return decorated


def parse_positive_int(value: str | int | None, default: int = 1) -> int:
    if value is None:
        return default
    try:
        parsed = int(value)
    except (TypeError, ValueError):
        return default
    return parsed if parsed > 0 else default


def _parse_single_equipment_row(
    eq_id_raw: str, eq_qty_raw: str, eq_min_raw: str
) -> dict[str, Any] | None:
    """Parse one equipment row; return None if the row is blank."""
    if not (eq_id_raw or eq_qty_raw or eq_min_raw):
        return None

    try:
        eq_id = int(eq_id_raw)
    except (TypeError, ValueError):
        raise ValueError("Wybierz poprawny sprzęt.") from None
    if eq_id <= 0:
        raise ValueError("Wybierz poprawny sprzęt.")

    eq_min = None
    if eq_min_raw:
        try:
            eq_min = int(eq_min_raw)
        except (TypeError, ValueError):
            raise ValueError("Czas użycia sprzętu musi być liczbą całkowitą.") from None
        if eq_min is not None and eq_min <= 0:
            raise ValueError("Czas użycia sprzętu musi być większy od 0.")

    eq_qty = 1
    if eq_qty_raw:
        try:
            eq_qty = int(eq_qty_raw)
        except (TypeError, ValueError):
            raise ValueError("Ilość sprzętu musi być liczbą całkowitą.") from None
        if eq_qty <= 0:
            raise ValueError("Ilość sprzętu musi być większa od 0.")

    return {
        "equipment_id": eq_id,
        "quantity_used": eq_qty,
        "minutes_used": eq_min,
    }


def parse_trip_equipment_form(form: Any) -> list[dict[str, Any]]:
    """Parse and validate trip equipment rows from submitted form data.

    Expects parallel arrays: ``eq_id[]``, ``eq_qty[]``, ``eq_min[]``.
    Returns normalized rows for TripRepository in shape:
    ``{'equipment_id': int, 'quantity_used': int, 'minutes_used': int}``.
    Raises ``ValueError`` with user-facing validation messages on invalid input.
    """
    eq_ids = form.getlist("eq_id[]")
    eq_qtys = form.getlist("eq_qty[]")
    eq_mins = form.getlist("eq_min[]")
    max_len = max(len(eq_ids), len(eq_qtys), len(eq_mins), 0)

    equipment_used = []
    for i in range(max_len):
        eq_id_raw = (eq_ids[i] if i < len(eq_ids) else "").strip()
        eq_qty_raw = (eq_qtys[i] if i < len(eq_qtys) else "").strip()
        eq_min_raw = (eq_mins[i] if i < len(eq_mins) else "").strip()

        row = _parse_single_equipment_row(eq_id_raw, eq_qty_raw, eq_min_raw)
        if row is not None:
            equipment_used.append(row)

    return equipment_used


_ISO_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def normalize_iso_date(value: str | date | datetime | int | None) -> str | None:
    """Normalize different DB date representations to YYYY-MM-DD string."""
    match value:
        case None | "":
            return None
        case datetime() as dt:
            return dt.date().isoformat()
        case date() as d:
            return d.isoformat()
        case _:
            text = str(value).strip()
            if not text:
                return None

            # Handle values like "YYYY-MM-DD HH:MM:SS" or ISO datetime variants.
            if "T" in text:
                text = text.split("T", 1)[0]
            elif " " in text:
                text = text.split(" ", 1)[0]

            try:
                return date.fromisoformat(text).isoformat()
            except ValueError:
                return None


def days_since_iso_date(
    value: str | date | datetime | None, today: date | None = None
) -> int | None:
    """Return number of days since a date-like value, or None if invalid."""
    normalized = normalize_iso_date(value)
    if normalized is None:
        return None

    ref = today or date.today()
    try:
        return (ref - date.fromisoformat(normalized)).days
    except ValueError:
        return None


def _validate_date_bound(value: str | None, name: str) -> str:
    """Validate one optional filter bound as a complete ``YYYY-MM-DD`` date."""
    text = (value or "").strip()
    if not text:
        return ""
    if not _ISO_DATE_RE.fullmatch(text):
        raise ValueError(f"Data '{name}' musi mieć format YYYY-MM-DD.")
    try:
        return date.fromisoformat(text).isoformat()
    except ValueError:
        raise ValueError(f"Data '{name}' musi mieć format YYYY-MM-DD.") from None


def validate_date_range(od: str | None, do_: str | None) -> tuple[str, str]:
    """Normalize and validate optional ``od``/``do`` date filters.

    Raises ``ValueError`` with a user-facing message on malformed or inverted
    ranges; routes map it to HTTP 400 instead of letting PostgreSQL raise.
    """
    od_norm = _validate_date_bound(od, "od")
    do_norm = _validate_date_bound(do_, "do")
    if od_norm and do_norm and od_norm > do_norm:
        raise ValueError("Data 'od' nie może być późniejsza niż 'do'.")
    return od_norm, do_norm


def build_date_where(
    okres: str | None,
    od: str | None,
    do_: str | None,
    alias: str = "t",
) -> tuple[list[str], list[str]]:
    today = date.today()
    parts: list[str] = []
    params: list[str] = []

    match okres:
        case "ten":
            first = today.replace(day=1).isoformat()
            last = today.isoformat()
            parts.append(f"{alias}.date BETWEEN %s AND %s")
            params += [first, last]
        case "poprzedni":
            first_this = today.replace(day=1)
            last_prev = (first_this - timedelta(days=1)).isoformat()
            first_prev = (first_this - timedelta(days=1)).replace(day=1).isoformat()
            parts.append(f"{alias}.date BETWEEN %s AND %s")
            params += [first_prev, last_prev]
        case _:
            if od or do_:
                if od:
                    parts.append(f"{alias}.date >= %s")
                    params.append(od)
                if do_:
                    parts.append(f"{alias}.date <= %s")
                    params.append(do_)

    return parts, params


def paginate(
    conn: Any,
    cur: Any,
    count_sql: str,
    count_params: list[Any],
    data_sql: str,
    data_params: list[Any],
    page: int,
    page_size: int = 50,
) -> tuple[list[dict[str, Any]], int, int, int]:
    page = max(1, page)
    offset = (page - 1) * page_size

    # Fast path: fetch page data and total rows in one query via window function.
    window_sql = f"""
        SELECT page_rows.*, COUNT(*) OVER() AS __total_count
        FROM ({data_sql}) AS page_rows
        LIMIT %s OFFSET %s
    """
    cur.execute(window_sql, data_params + [page_size, offset])
    rows = cur.fetchall()

    if rows:
        total = rows[0]["__total_count"]
        total_pages = max(1, (total + page_size - 1) // page_size)
        entries = [{k: v for k, v in row.items() if k != "__total_count"} for row in rows]
        return entries, total, total_pages, page

    # Fallback for out-of-range pages while keeping behavior stable.
    cur.execute(count_sql, count_params)
    count_row = cur.fetchone()
    total = count_row[0] if isinstance(count_row, tuple) else count_row["count"] if count_row else 0
    total_pages = max(1, (total + page_size - 1) // page_size)
    page = max(1, min(page, total_pages))
    offset = (page - 1) * page_size

    cur.execute(window_sql, data_params + [page_size, offset])
    rows = cur.fetchall()
    entries = [{k: v for k, v in row.items() if k != "__total_count"} for row in rows]
    return entries, total, total_pages, page


def ensure_non_empty_text(value: str | None, field_name: str) -> str:
    text = (value or "").strip()
    if not text:
        raise ValueError(f"{field_name} jest wymagany.")
    return text


def validate_iso_date(
    value: str | None,
    field_name: str = "Data",
    max_future_days: int = 365,
) -> str:
    text = (value or "").strip()
    if not text:
        raise ValueError(f"{field_name} jest wymagana.")
    if not _ISO_DATE_RE.fullmatch(text):
        raise ValueError(f"{field_name} musi mieć format YYYY-MM-DD.")

    try:
        parsed = date.fromisoformat(text)
    except ValueError:
        raise ValueError(f"{field_name} musi mieć format YYYY-MM-DD.") from None

    if parsed > date.today() + timedelta(days=max_future_days):
        raise ValueError(f"{field_name} nie może być zbyt odległa w przyszłości.")
    return parsed.isoformat()


def parse_positive_int_field(value: str | int | None, field_name: str) -> int | None:
    if value is None or value == "":
        return None
    try:
        parsed = int(value)
    except (TypeError, ValueError):
        raise ValueError(f"{field_name} musi być liczbą całkowitą.") from None
    if parsed <= 0:
        raise ValueError(f"{field_name} musi być większy od 0.")
    return parsed


def parse_nonnegative_int_field(value: str | int | None, field_name: str) -> int | None:
    if value is None or value == "":
        return None
    try:
        parsed = int(value)
    except (TypeError, ValueError):
        raise ValueError(f"{field_name} musi być liczbą całkowitą.") from None
    if parsed < 0:
        raise ValueError(f"{field_name} nie może być ujemny.")
    return parsed


def parse_positive_float_field(value: str | float | None, field_name: str) -> float | None:
    if value is None or value == "":
        return None
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        raise ValueError(f"{field_name} musi być liczbą.") from None
    if parsed <= 0:
        raise ValueError(f"{field_name} musi być większy od 0.")
    return parsed


def require_float_field(value: str | float | None, field_name: str) -> float | None:
    """Like ``parse_positive_float_field`` but raises ``ValidationError`` instead of ``ValueError``.

    Intended for use in route handlers that map ``ValidationError`` → HTTP 422.
    """
    from backend.domain.exceptions import ValidationError  # local import avoids circular dep

    try:
        return parse_positive_float_field(value, field_name)
    except ValueError as exc:
        raise ValidationError(str(exc)) from exc


def require_int_field(value: str | int | None, field_name: str) -> int | None:
    """Like ``parse_positive_int_field`` but raises ``ValidationError`` instead of ``ValueError``.

    Intended for use in route handlers that map ``ValidationError`` → HTTP 422.
    """
    from backend.domain.exceptions import ValidationError  # local import avoids circular dep

    try:
        return parse_positive_int_field(value, field_name)
    except ValueError as exc:
        raise ValidationError(str(exc)) from exc


def validate_odometer_range(
    odo_start: int | None,
    odo_end: int | None,
) -> None:
    if odo_start is not None and odo_end is not None and odo_end < odo_start:
        raise ValueError("Km koniec nie może być mniejszy niż km start.")


# Maximum lengths for text fields (PostgreSQL TEXT has no limit, but UI and
# performance benefit from sane caps).
MAX_TEXT_LENGTHS: dict[str, int] = {
    "driver": 100,
    "purpose": 200,
    "notes": 500,
    "description": 500,
    "username": 50,
    "display_name": 100,
}


def validate_text_length(value: str, field_name: str, max_length: int | None = None) -> str:
    """Strip and validate text length. Raises ``ValueError`` if too long."""
    if max_length is None:
        max_length = MAX_TEXT_LENGTHS.get(field_name, 500)
    value = value.strip()
    if len(value) > max_length:
        raise ValueError(
            f"Pole '{field_name}' nie może przekraczać {max_length} znaków (podano {len(value)})."
        )
    return value


def format_size(num_bytes: int) -> str:
    """Human size (1 MB = 1 MiB), rounded down so a limit is never overstated."""
    if num_bytes < 1024 * 1024:
        return f"{max(num_bytes // 1024, 0)} KB"
    tenths = math.floor(num_bytes / (1024 * 1024) * 10) / 10
    text = f"{tenths:.1f}".rstrip("0").rstrip(".")
    return f"{text.replace('.', ',')} MB"
