import logging
from contextlib import suppress

from backend.db import get_cursor, get_pool

logger = logging.getLogger(__name__)


# B.12 — DECYZJA (architektura pooli):
# AuditService używa WSPÓŁDZIELONEGO poolu aplikacji (get_pool(), maxconn=5),
# a nie własnego osobnego poolu.
#
# Zalety wybranej opcji:
#  - Zapisy audytu są bardzo rzadkie i krótkie (pojedynczy INSERT) — nie ma
#    ryzyka wyczerpania 5 połączeń, bo blokada trwa ułamek ms.
#  - Jeden pool = jeden limit połączeń dla całego procesu → przewidywalne
#    zużycie FD/zasobów na Postgres (szczególnie pod PgBouncer w trybie
#    transaction pooling).
#  - Regeneracja wymusza, że wpis audytu siedzi w osobnej transakcji poza
#    głównym flow — izolacja commitowa zostaje zachowana bez osobnego poolu.
#
# Odrzucona opcja osobnego poolu dla audytów (maxconn=2): przy stale 2
# dodatkowych połączeniach na proces nieproporcjonalny koszt w stosunku do
# bardzo niskiej częstotliwości zapisów; komplikuje też monitoring (2x pule).
class AuditService:
    @staticmethod
    def log(
        action: str,
        obj_name: str,
        details: str,
        *,
        user_id: int | None = None,
        username: str | None = None,
    ) -> None:
        """
        Zapisuje zdarzenie w audycie w niezależnej transakcji, aby
        nie zaburzać i nie przedwcześnie commitować głównej transakcji zgłoszenia HTTP.
        """
        pool = get_pool()
        conn = None
        try:
            conn = pool.getconn()
            conn.autocommit = False
            with get_cursor(conn) as cur:
                cur.execute(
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
            logger.error("Nie udało się zapisać audytu: %s", e)
        finally:
            if conn is not None:
                pool.putconn(conn, close=bool(conn.closed))
