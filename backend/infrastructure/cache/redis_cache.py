import datetime
import json
import logging
import os
import threading
import time
from collections import OrderedDict
from decimal import Decimal
from typing import Any, cast

import redis

logger = logging.getLogger(__name__)

MISSING = object()  # sentinel for cache misses
UNAVAILABLE = object()  # sentinel: authoritative cache store cannot be read


class CustomJSONEncoder(json.JSONEncoder):
    def default(self, o: Any) -> Any:
        if isinstance(o, (datetime.date, datetime.datetime)):
            return o.isoformat()
        if isinstance(o, Decimal):
            return float(o)
        return super().default(o)


class RedisCache:
    """Warstwa buforowania używająca Redis z fallbackiem na in-memory.

    Zapewnia tag-based invalidation i bezpieczną serializację typów bazodanowych.
    """

    _REDIS_FAILURE_LOG_INTERVAL = 60.0
    _CONNECT_RETRY_INTERVAL = 30.0

    def __init__(self, url: str | None = None):
        self.url = url or os.environ.get("REDIS_URL")
        self.redis: redis.Redis | None = None
        self._in_memory: OrderedDict[str, dict[str, Any]] = OrderedDict()
        # Guards every read/write of the fallback store. A Gunicorn gthread
        # worker shares it between request threads, so mutating it during a
        # concurrent invalidation iteration would raise "OrderedDict mutated
        # during iteration". Never held across Redis network I/O.
        self._in_memory_lock = threading.Lock()
        self._MAX_SIZE: int = 1024
        self._last_redis_failure_log = 0.0
        self._last_connect_attempt = 0.0
        self._last_connect_failed = False

        if self.url:
            try:
                self.redis = redis.from_url(
                    self.url,
                    decode_responses=True,
                    socket_connect_timeout=2,
                    socket_timeout=2,
                )
                self.redis.ping()
                logger.info("Połączono z cache Redis.")
            except (redis.ConnectionError, redis.TimeoutError):
                logger.warning(
                    "Brak połączenia z Redis, używam in-memory cache. "
                    "Przy wielu workerach liczniki (np. blokada logowania) "
                    "nie będą współdzielone między procesami."
                )
                self.redis = None
                self._last_connect_attempt = time.monotonic()
                self._last_connect_failed = True

    def _note_redis_failure(self, operation: str) -> None:
        """Log a Redis outage at most once per minute to avoid log flooding."""
        now = time.monotonic()
        if now - self._last_redis_failure_log >= self._REDIS_FAILURE_LOG_INTERVAL:
            self._last_redis_failure_log = now
            logger.warning("Redis niedostępny podczas %s; używam in-memory cache.", operation)

    def _ensure_redis(self) -> bool:
        """(Re)connect lazily so a failed startup probe is not permanent."""
        if self.redis is not None:
            return True
        if not self.url:
            return False
        now = time.monotonic()
        # Cooldown only after a *failed* attempt: if the last attempt succeeded
        # (client cleared later by an unrelated failure), a fresh auth read must
        # not be suppressed for 30 s.
        if (
            self._last_connect_failed
            and now - self._last_connect_attempt < self._CONNECT_RETRY_INTERVAL
        ):
            return False
        self._last_connect_attempt = now
        try:
            client = redis.from_url(
                self.url,
                decode_responses=True,
                socket_connect_timeout=2,
                socket_timeout=2,
            )
            client.ping()
        except (redis.ConnectionError, redis.TimeoutError):
            self._last_connect_failed = True
            self._note_redis_failure("connect")
            return False
        self._last_connect_failed = False
        self.redis = client
        logger.info("Połączono z cache Redis.")
        return True

    def _redis_client(self) -> redis.Redis | None:
        """Live client for ordinary operations, retrying the connection if needed."""
        return self.redis if self._ensure_redis() else None

    def _redis_failed(self, operation: str, client: redis.Redis) -> None:
        """Record a failed operation; drop the client only if still current.

        A late failure from an old client must not discard a replacement that
        another operation installed in the meantime.
        """
        self._note_redis_failure(operation)
        if self.redis is client:
            self.redis = None

    def has(self, key: str) -> bool:
        client = self._redis_client()
        if client is not None:
            try:
                return bool(client.exists(key))
            except (redis.ConnectionError, redis.TimeoutError):
                self._redis_failed("exists", client)
        with self._in_memory_lock:
            return key in self._in_memory

    def _get_in_memory(self, key: str) -> Any:
        now = time.monotonic()
        with self._in_memory_lock:
            entry = self._in_memory.get(key)
            if entry and entry["expires_at"] > now:
                self._in_memory.move_to_end(key)
                return entry["value"]

            # Cleanup expired
            if entry:
                self._in_memory.pop(key, None)
            return MISSING

    def get(self, key: str) -> Any:
        client = self._redis_client()
        if client is not None:
            try:
                val = cast(str | None, client.get(key))
                return json.loads(val) if val else MISSING
            except (redis.ConnectionError, redis.TimeoutError):
                self._redis_failed("get", client)

        # In-memory fallback
        return self._get_in_memory(key)

    def get_strict(self, key: str) -> Any:
        """Read security-critical state without trusting the local fallback.

        Returns ``UNAVAILABLE`` when Redis is configured but cannot be read,
        so callers (lockout, session validity) fail closed or consult their
        authoritative store instead of treating a timed-out read as a miss.
        Ordinary cached data should keep using ``get``.
        """
        if self._ensure_redis():
            client = self.redis
            if client is not None:
                try:
                    val = cast(str | None, client.get(key))
                    return json.loads(val) if val else MISSING
                except (redis.ConnectionError, redis.TimeoutError):
                    self._redis_failed("get_strict", client)  # reconnect later
                    return UNAVAILABLE
        if self.url:
            # Redis was configured but is unavailable: per-process memory
            # cannot answer authoritatively.
            return UNAVAILABLE
        # No Redis configured (development/tests): memory is the real store.
        return self._get_in_memory(key)

    def set(self, key: str, value: Any, ttl_seconds: int, tags: list[str] | None = None) -> None:
        ttl_seconds = max(1, int(ttl_seconds))
        tags = tags or []
        client = self._redis_client()
        if client is not None:
            try:
                serialized = json.dumps(value, cls=CustomJSONEncoder)
                pipe = client.pipeline()
                pipe.setex(key, ttl_seconds, serialized)
                for tag in tags:
                    tag_key = f"tag:{tag}"
                    pipe.sadd(tag_key, key)
                    pipe.expire(tag_key, ttl_seconds)
                pipe.execute()
                return
            except (redis.ConnectionError, redis.TimeoutError):
                self._redis_failed("set", client)

        # In-memory fallback
        # Wymuszamy serializację/deserializację, żeby unikać problemów
        # ze zmianami obiektów mutowalnych
        # i naśladować zachowanie Redis (gdzie daty stają się stringami).
        try:
            val_to_store = json.loads(json.dumps(value, cls=CustomJSONEncoder))
        except TypeError:
            val_to_store = value

        with self._in_memory_lock:
            self._in_memory[key] = {
                "value": val_to_store,
                "expires_at": time.monotonic() + ttl_seconds,
                "tags": tags,
            }
            self._in_memory.move_to_end(key)
            while len(self._in_memory) > self._MAX_SIZE:
                self._in_memory.popitem(last=False)

    def invalidate_tags(self, tags: list[str]) -> None:
        """Inwaliduje wszystkie klucze powiązane z podanymi tagami."""
        if not tags:
            return

        client = self._redis_client()
        if client is not None:
            try:
                pipe = client.pipeline()
                keys_to_delete = set()

                for tag in tags:
                    tag_key = f"tag:{tag}"
                    keys: set[str] = cast(set, client.smembers(tag_key))
                    if keys:
                        keys_to_delete.update(keys)
                    pipe.delete(tag_key)

                if keys_to_delete:
                    pipe.delete(*keys_to_delete)
                pipe.execute()
                return
            except (redis.ConnectionError, redis.TimeoutError):
                self._redis_failed("invalidate_tags", client)

        # In-memory fallback
        with self._in_memory_lock:
            keys_to_delete = []
            for key, entry in self._in_memory.items():
                entry_tags = entry.get("tags", [])
                if any(t in entry_tags for t in tags):
                    keys_to_delete.append(key)

            for k in keys_to_delete:
                self._in_memory.pop(k, None)

    def delete(self, key: str) -> None:
        """Usuwa klucz z cache (Redis lub in-memory)."""
        client = self._redis_client()
        if client is not None:
            try:
                client.delete(key)
                return
            except (redis.ConnectionError, redis.TimeoutError):
                self._redis_failed("delete", client)
        with self._in_memory_lock:
            self._in_memory.pop(key, None)

    def increment(self, key: str, ttl_seconds: int = 900) -> int:
        """Atomowy licznik z TTL (np. nieudane próby logowania).

        Zwraca nową wartość. W Redis operacja jest atomowa (INCR + EXPIRE
        przy pierwszym trafieniu); w trybie in-memory wystarcza na
        pojedynczy proces (Flask dev / jeden worker) — przy wielu workerach
        wymagany jest Redis (jest to wymuszane w produkcji).
        """
        ttl_seconds = max(1, int(ttl_seconds))
        client = self._redis_client()
        if client is not None:
            try:
                new_value = cast(int, client.incr(key))
                # Install the TTL only when missing (first increment or a lost
                # EXPIRE); never prolong an existing lockout.
                self._expire_if_missing(client, key, ttl_seconds)
                return int(new_value)
            except (redis.ConnectionError, redis.TimeoutError):
                self._redis_failed("increment", client)
        with self._in_memory_lock:
            entry = self._in_memory.get(key)
            current = entry["value"] if entry and entry["expires_at"] > time.monotonic() else 0
            new_value = int(current) + 1
            # Store only in the local fallback: writing a non-atomic counter into
            # shared Redis via SETEX would let workers overwrite each other's INCR.
            ttl_seconds = max(1, int(ttl_seconds))
            self._in_memory[key] = {
                "value": new_value,
                "expires_at": time.monotonic() + ttl_seconds,
                "tags": [],
            }
            self._in_memory.move_to_end(key)
            while len(self._in_memory) > self._MAX_SIZE:
                self._in_memory.popitem(last=False)
            return new_value

    def _expire_if_missing(self, client: redis.Redis, key: str, ttl_seconds: int) -> None:
        """Set a TTL only when the key has none.

        ``EXPIRE ... NX`` is atomic and never resets an existing deadline. On a
        server that rejects the conditional form (Redis < 7) it degrades to a
        checked plain EXPIRE so a counter is never left without a deadline.
        """
        ttl = max(1, int(ttl_seconds))
        try:
            client.expire(key, ttl, nx=True)
            return
        except redis.ResponseError:
            pass  # server does not support conditional EXPIRE
        try:
            if cast(int, client.ttl(key)) < 0:
                client.expire(key, ttl)
        except redis.ResponseError:
            logger.warning("Redis odrzucił EXPIRE; licznik może nie mieć terminu.")

    def ensure_expiry(self, key: str, ttl_seconds: int) -> None:
        """Give a counter its TTL back when a previous EXPIRE was lost."""
        client = self._redis_client()
        if client is None:
            return
        try:
            self._expire_if_missing(client, key, ttl_seconds)
        except (redis.ConnectionError, redis.TimeoutError):
            self._redis_failed("ensure_expiry", client)

    def invalidate_prefix(self, prefix: str) -> None:
        """Inwaliduje klucze po prefiksie (legacy)."""
        client = self._redis_client()
        if client is not None:
            try:
                cursor = 0
                while True:
                    new_cursor, keys = cast(
                        tuple[int, list],
                        client.scan(cursor=cursor, match=f"{prefix}*", count=100),
                    )
                    if keys:
                        client.delete(*keys)
                    if new_cursor == 0:
                        break
                    cursor = new_cursor
                return
            except (redis.ConnectionError, redis.TimeoutError):
                self._redis_failed("invalidate_prefix", client)

        # In-memory fallback
        with self._in_memory_lock:
            keys_to_delete = [k for k in list(self._in_memory.keys()) if k.startswith(prefix)]
            for k in keys_to_delete:
                self._in_memory.pop(k, None)

    def clear(self) -> None:
        with self._in_memory_lock:
            self._in_memory.clear()
