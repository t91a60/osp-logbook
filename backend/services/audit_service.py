import logging
from contextlib import suppress
from typing import Any

from backend.db import get_cursor, get_pool

logger = logging.getLogger(__name__)


class AuditService:
    @staticmethod
    def log(
        action: str,
        obj_name: str,
        details: str,
        *,
        user_id: int | None = None,
        username: str | None = None,
        cur: Any | None = None,
    ) -> None:
        if cur is not None:
            try:
                cur.execute(
                    """
                    INSERT INTO audit_log (user_id, username, action, object, details)
                    VALUES (%s, %s, %s, %s, %s)
                """,
                    (user_id, username, action, obj_name, details),
                )
            except Exception as e:
                logger.error("Nie udalo sie zapisac audytu: %s", e)
                raise
            return

        pool = get_pool()
        conn = None
        try:
            conn = pool.getconn()
            conn.autocommit = False
            with get_cursor(conn) as inner_cur:
                inner_cur.execute(
                    """
                    INSERT INTO audit_log (user_id, username, action, object, details)
                    VALUES (%s, %s, %s, %s, %s)
                """,
                    (user_id, username, action, obj_name, details),
                )
            conn.commit()
        except Exception as e:
            if conn is not None and not conn.closed:
                with suppress(Exception):
                    conn.rollback()
            logger.error("Nie udalo sie zapisac audytu: %s", e)
        finally:
            if conn is not None:
                pool.putconn(conn, close=bool(conn.closed))
