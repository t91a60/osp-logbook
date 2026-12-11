"""Concurrency regression tests for the RedisCache in-memory fallback.

The fallback store (an ``OrderedDict``) is shared by every request thread in a
Gunicorn ``gthread`` worker. Without a lock a ``set`` from one thread can
mutate the dict while ``invalidate_tags``/``invalidate_prefix`` iterate it,
which raises ``RuntimeError: OrderedDict mutated during iteration`` and can
corrupt the LRU order. These tests exercise that shared state directly with no
Redis configured, so memory is the authoritative store.
"""

import sys
import threading
from collections.abc import Callable

import pytest

from backend.infrastructure.cache.redis_cache import MISSING, RedisCache


@pytest.fixture(autouse=True)
def _fast_thread_switching():
    """Force frequent GIL switches so unsynchronised races surface quickly."""
    previous = sys.getswitchinterval()
    sys.setswitchinterval(1e-6)
    try:
        yield
    finally:
        sys.setswitchinterval(previous)


@pytest.fixture(autouse=True)
def _use_memory_cache(monkeypatch):
    """Ignore any local REDIS_URL so every RedisCache uses the memory store."""
    monkeypatch.delenv("REDIS_URL", raising=False)


def _in_memory_cache() -> RedisCache:
    cache = RedisCache(url=None)
    assert cache.redis is None
    return cache


def _run_threads(workers: list[Callable[[], None]], timeout: float = 30.0) -> list[BaseException]:
    """Run workers simultaneously; return every exception they raised."""
    errors: list[BaseException] = []
    barrier = threading.Barrier(len(workers))

    def runner(work: Callable[[], None]) -> None:
        try:
            barrier.wait(timeout=10)
            work()
        except BaseException as exc:  # noqa: BLE001 - surfaced by the assertion
            errors.append(exc)

    threads = [threading.Thread(target=runner, args=(work,)) for work in workers]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=timeout)

    assert not any(thread.is_alive() for thread in threads), "worker thread hung"
    return errors


def test_concurrent_set_with_invalidation_does_not_raise():
    """Writers inserting keys must not break concurrent tag/prefix invalidation."""
    cache = _in_memory_cache()
    for i in range(200):
        cache.set(f"seed:{i}", i, ttl_seconds=300, tags=["shared"])

    iterations = 1500

    def writer(offset: int) -> Callable[[], None]:
        def run() -> None:
            for i in range(iterations):
                cache.set(
                    f"write:{offset}:{i}",
                    {"offset": offset, "i": i},
                    ttl_seconds=300,
                    tags=["shared", "written"],
                )

        return run

    def tag_invalidator() -> None:
        for _ in range(iterations):
            cache.invalidate_tags(["shared"])

    def prefix_invalidator() -> None:
        for _ in range(iterations):
            cache.invalidate_prefix("write:")

    errors = _run_threads(
        [
            writer(0),
            writer(1),
            writer(2),
            tag_invalidator,
            prefix_invalidator,
        ]
    )

    assert errors == []
    # The store still works and respects its size bound after the storm.
    cache.set("after", "value", ttl_seconds=60)
    assert cache.get("after") == "value"
    assert len(cache._in_memory) <= cache._MAX_SIZE


def test_concurrent_get_set_delete_returns_consistent_values():
    """Per-key round trips stay consistent while other threads churn the store."""
    cache = _in_memory_cache()
    iterations = 500
    keys_per_worker = 20
    mismatches: list[str] = []

    def worker(slot: int) -> Callable[[], None]:
        def run() -> None:
            for i in range(iterations):
                key = f"slot:{slot}:{i % keys_per_worker}"
                expected = f"{slot}:{i % keys_per_worker}"
                cache.set(key, expected, ttl_seconds=300, tags=["slots"])
                actual = cache.get(key)
                if actual is not MISSING and actual != expected:
                    mismatches.append(f"{key}: expected {expected!r}, got {actual!r}")
                cache.delete(key)

        return run

    errors = _run_threads([worker(slot) for slot in range(6)])

    assert errors == []
    assert mismatches == []


def test_concurrent_increment_is_atomic():
    """No counter update is lost when several threads increment one key."""
    cache = _in_memory_cache()
    threads = 8
    iterations = 200

    def worker() -> Callable[[], None]:
        def run() -> None:
            for _ in range(iterations):
                cache.increment("counter", ttl_seconds=300)

        return run

    errors = _run_threads([worker() for _ in range(threads)])

    assert errors == []
    assert cache.get("counter") == threads * iterations
