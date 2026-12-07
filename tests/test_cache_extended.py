"""Tests for cache_service — get_vehicles_cached, FIFO eviction, and edge cases."""

from unittest.mock import MagicMock, patch

import pytest

from backend.services import cache_service


@pytest.fixture(autouse=True)
def _force_in_memory_and_clear():
    """Force in-memory mode and clear state before/after each test.

    Unit tests must not depend on an ambient Redis connection — Redis
    behaviour is covered by integration tests instead.
    """
    cache = cache_service.cache
    previous_redis = cache.redis
    previous_url = cache.url
    cache.redis = None
    # url must be neutralized too: a configured URL makes operations attempt a
    # reconnect and bypass the in-memory store this fixture is testing.
    cache.url = None
    cache._in_memory.clear()
    yield
    cache._in_memory.clear()
    cache.redis = previous_redis
    cache.url = previous_url


class TestStrictReadReconnect:
    @patch("backend.infrastructure.cache.redis_cache.redis.from_url")
    def test_reconnects_after_failed_startup_probe(self, mock_from_url, monkeypatch):
        """A failed startup ping must not permanently disable strict reads."""
        import redis as redis_module

        from backend.infrastructure.cache.redis_cache import RedisCache

        monkeypatch.setenv("REDIS_URL", "redis://localhost:6379/0")
        broken = MagicMock()
        broken.ping.side_effect = redis_module.ConnectionError()
        mock_from_url.return_value = broken
        cache = RedisCache()
        assert cache.redis is None

        healthy = MagicMock()
        healthy.get.return_value = '"value"'
        mock_from_url.return_value = healthy
        cache._last_connect_attempt = 0.0

        assert cache.get_strict("k") == "value"
        healthy.ping.assert_called_once()

    @patch("backend.infrastructure.cache.redis_cache.redis.from_url")
    def test_ordinary_get_reconnects_after_failed_startup_probe(self, mock_from_url, monkeypatch):
        """Ordinary reads also leave local memory once Redis is reachable again."""
        import redis as redis_module

        from backend.infrastructure.cache.redis_cache import RedisCache

        monkeypatch.setenv("REDIS_URL", "redis://localhost:6379/0")
        broken = MagicMock()
        broken.ping.side_effect = redis_module.ConnectionError()
        mock_from_url.return_value = broken
        cache = RedisCache()
        assert cache.redis is None

        healthy = MagicMock()
        healthy.get.return_value = '"value"'
        mock_from_url.return_value = healthy
        cache._last_connect_attempt = 0.0

        assert cache.get("k") == "value"

    def test_increment_installs_ttl_without_prolonging(self):
        """TTL is set with NX: a lost EXPIRE is repaired, an existing one kept."""
        from backend.infrastructure.cache.redis_cache import RedisCache

        cache = RedisCache()
        client = MagicMock()
        client.incr.return_value = 5
        cache.redis = client

        assert cache.increment("k", 60) == 5
        client.expire.assert_called_once_with("k", 60, nx=True)

    def test_increment_fallback_does_not_touch_shared_setter(self, monkeypatch):
        from backend.infrastructure.cache.redis_cache import RedisCache

        # No ambient Redis URL: the test must exercise the local fallback.
        monkeypatch.delenv("REDIS_URL", raising=False)
        cache = RedisCache()
        with patch.object(cache, "set") as mock_set:
            assert cache.increment("k", 60) == 1
        mock_set.assert_not_called()
        assert cache._in_memory["k"]["value"] == 1

    def test_increment_repairs_ttl_without_conditional_expire(self):
        """Redis < 7 rejects EXPIRE NX: a missing TTL is still repaired."""
        import redis as redis_module

        from backend.infrastructure.cache.redis_cache import RedisCache

        cache = RedisCache()
        client = MagicMock()
        client.incr.return_value = 5
        client.ttl.return_value = -1
        client.expire.side_effect = [redis_module.ResponseError("syntax error"), True]
        cache.redis = client

        assert cache.increment("k", 60) == 5
        assert client.expire.call_args_list[0].kwargs == {"nx": True}
        assert client.expire.call_args_list[1].args == ("k", 60)

    def test_late_failure_does_not_clear_replacement_client(self):
        from backend.infrastructure.cache.redis_cache import RedisCache

        cache = RedisCache()
        old_client = MagicMock()
        replacement = MagicMock()
        cache.redis = replacement

        cache._redis_failed("get", old_client)

        assert cache.redis is replacement

    @patch("backend.infrastructure.cache.redis_cache.redis.from_url")
    def test_strict_read_retries_after_recent_successful_connect(self, mock_from_url, monkeypatch):
        """An unrelated failure must not suppress a fresh auth read for 30 s."""
        import time

        from backend.infrastructure.cache.redis_cache import RedisCache

        monkeypatch.setenv("REDIS_URL", "redis://localhost:6379/0")
        mock_from_url.return_value = MagicMock()
        cache = RedisCache()
        assert cache.redis is not None

        cache.redis = None  # cleared by an unrelated ordinary cache failure
        cache._last_connect_attempt = time.monotonic()  # inside the cooldown
        cache._last_connect_failed = False

        replacement = MagicMock()
        replacement.get.return_value = '"value"'
        mock_from_url.return_value = replacement

        assert cache.get_strict("k") == "value"


class TestGetVehiclesCached:
    """Test the get_vehicles_cached wrapper function."""

    @patch("backend.services.cache_service.get_or_set")
    def test_calls_get_or_set_with_correct_key(self, mock_get_or_set):
        mock_get_or_set.return_value = [{"id": 1, "name": "Fiat Ducato"}]
        result = cache_service.get_vehicles_cached()
        mock_get_or_set.assert_called_once()
        call_args = mock_get_or_set.call_args
        assert call_args[0][0] == "vehicles:all"
        assert call_args[0][1] == 300
        assert result == [{"id": 1, "name": "Fiat Ducato"}]

    @patch("backend.services.cache_service.get_or_set")
    def test_returns_empty_list_when_no_vehicles(self, mock_get_or_set):
        mock_get_or_set.return_value = []
        result = cache_service.get_vehicles_cached()
        assert result == []


class TestCacheFIFOEviction:
    """Test that cache evicts oldest entries when exceeding MAX_SIZE."""

    def test_evicts_oldest_when_full(self):
        """When cache exceeds max size, oldest entries are evicted."""
        original_max = cache_service.cache._MAX_SIZE
        try:
            # Temporarily reduce max size for testing
            cache_service.cache._MAX_SIZE = 5
            for i in range(7):
                cache_service.get_or_set(f"key{i}", 60, lambda i=i: f"val{i}")

            # Should have at most 5 entries
            assert len(cache_service.cache._in_memory) <= 5
            # Oldest keys (key0, key1) should be evicted
            assert "key0" not in cache_service.cache._in_memory
            assert "key1" not in cache_service.cache._in_memory
            # Newest keys should be present
            assert "key6" in cache_service.cache._in_memory
            assert "key5" in cache_service.cache._in_memory
        finally:
            cache_service.cache._MAX_SIZE = original_max


class TestCacheGetOrSetEdgeCases:
    """Additional edge cases for get_or_set."""

    def test_loader_exception_propagates(self):
        """If loader raises, exception propagates to caller."""
        import pytest

        def bad_loader():
            raise RuntimeError("DB down")

        with pytest.raises(RuntimeError, match="DB down"):
            cache_service.get_or_set("failing", 60, bad_loader)

    def test_negative_ttl_treated_as_one_second(self):
        """Negative TTL uses max(1, ...) = 1 second."""
        cache_service.get_or_set("neg_ttl", -10, lambda: "val")
        entry = cache_service.cache._in_memory.get("neg_ttl")
        assert entry is not None

    def test_move_to_end_on_hit(self):
        """Accessing a cached key moves it to the end (LRU-like)."""
        cache_service.get_or_set("first", 60, lambda: "a")
        cache_service.get_or_set("second", 60, lambda: "b")
        cache_service.get_or_set("third", 60, lambda: "c")

        # Access 'first' to move it to end
        cache_service.get_or_set("first", 60, lambda: "WRONG")

        keys = list(cache_service.cache._in_memory.keys())
        assert keys[-1] == "first"

    def test_zero_value_cached(self):
        """Falsy values like 0 are cached (not treated as missing)."""
        call_count = 0

        def loader():
            nonlocal call_count
            call_count += 1
            return 0

        assert cache_service.get_or_set("zero", 60, loader) == 0
        assert cache_service.get_or_set("zero", 60, loader) == 0
        assert call_count == 1

    def test_false_value_cached(self):
        """Boolean False is cached."""
        call_count = 0

        def loader():
            nonlocal call_count
            call_count += 1
            return False

        assert cache_service.get_or_set("false", 60, loader) is False
        assert cache_service.get_or_set("false", 60, loader) is False
        assert call_count == 1

    def test_empty_string_value_cached(self):
        """Empty string is cached."""
        call_count = 0

        def loader():
            nonlocal call_count
            call_count += 1
            return ""

        assert cache_service.get_or_set("empty", 60, loader) == ""
        assert cache_service.get_or_set("empty", 60, loader) == ""
        assert call_count == 1
