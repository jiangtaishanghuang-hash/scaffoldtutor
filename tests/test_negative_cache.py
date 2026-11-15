"""负缓存（C4）：默认关闭、短 TTL、白名单与硬排除。"""

from __future__ import annotations

from lightweight.config import load_config, negative_cache_settings
from lightweight.negative_cache import (
    DEFAULT_ALLOWLIST,
    DEFAULT_MAX_ENTRIES,
    DEFAULT_TTL_SECONDS,
    NegativeCache,
    NegativeCacheConfig,
    negative_key,
)

KEY = "k" * 64


class Clock:
    def __init__(self, now: float = 1000.0) -> None:
        self.now = now

    def __call__(self) -> float:
        return self.now


def _config(**overrides: object) -> NegativeCacheConfig:
    values: dict[str, object] = {
        "enabled": True,
        "ttl_seconds": DEFAULT_TTL_SECONDS,
        "max_entries": DEFAULT_MAX_ENTRIES,
        "error_allowlist": DEFAULT_ALLOWLIST,
    }
    values.update(overrides)
    return NegativeCacheConfig(**values)  # type: ignore[arg-type]


def _enabled(**overrides: object) -> NegativeCache:
    return NegativeCache(_config(**overrides))


def test_default_config_is_disabled() -> None:
    config = NegativeCacheConfig()

    assert config.enabled is False
    assert config.ttl_seconds == DEFAULT_TTL_SECONDS == 30.0
    assert config.max_entries == DEFAULT_MAX_ENTRIES == 100
    assert config.error_allowlist == DEFAULT_ALLOWLIST


def test_settings_disable_negative_cache_when_not_enabled() -> None:
    settings = load_config({"LW_NEGATIVE_CACHE_ENABLED": "0"})

    enabled, _, _, _, error = negative_cache_settings(settings, positive_capacity=500)

    assert enabled is False
    assert error is None


def test_settings_clamp_ttl_to_hard_cap() -> None:
    settings = load_config({"LW_NEGATIVE_CACHE_TTL_SECONDS": "600"})

    enabled, ttl, _, _, error = negative_cache_settings(settings, positive_capacity=500)

    assert enabled is False
    assert ttl == 60
    assert error is None


def test_settings_reject_allowlist_with_forbidden_code() -> None:
    settings = load_config(
        {"LW_NEGATIVE_CACHE_ERROR_ALLOWLIST": "MODEL_TIMEOUT,ROLE_FORBIDDEN"}
    )

    enabled, _, _, _, error = negative_cache_settings(settings, positive_capacity=500)

    assert enabled is False
    assert error == "CACHE_CONFIG_INVALID"


def test_settings_clamp_capacity_to_hard_cap() -> None:
    settings = load_config({"LW_NEGATIVE_CACHE_MAX_ENTRIES": "900"})

    _, _, capacity, _, error = negative_cache_settings(settings, positive_capacity=500)

    assert capacity == 500
    assert error is None


def test_settings_reject_capacity_above_positive_cache() -> None:
    settings = load_config(
        {"LW_NEGATIVE_CACHE_ENABLED": "1", "LW_NEGATIVE_CACHE_MAX_ENTRIES": "400"}
    )

    enabled, _, _, _, error = negative_cache_settings(settings, positive_capacity=100)

    assert enabled is False
    assert error == "CACHE_CONFIG_INVALID"


def test_put_then_get_counts_hit() -> None:
    clock = Clock()
    cache = NegativeCache(_config(), clock=clock)

    assert cache.put(KEY, error_code="MODEL_TIMEOUT", message="模型超时") is True
    entry = cache.get(KEY)

    assert entry is not None
    assert entry["error_code"] == "MODEL_TIMEOUT"
    assert cache.stats()["neg_writes"] == 1
    assert cache.stats()["neg_hits"] == 1


def test_entry_fields_are_minimal() -> None:
    cache = _enabled()
    cache.put(KEY, error_code="MODEL_TIMEOUT", message="模型超时")

    entry = cache.get(KEY)

    assert entry is not None
    assert set(entry) == {"error_code", "message", "created_at", "expires_at"}
    assert entry["expires_at"] == entry["created_at"] + 30.0


def test_expired_entry_is_miss() -> None:
    clock = Clock()
    cache = NegativeCache(_config(), clock=clock)
    cache.put(KEY, error_code="MODEL_TIMEOUT", message="x")

    clock.now += 31

    assert cache.get(KEY) is None
    assert cache.stats()["neg_expired"] == 1


def test_lru_eviction_respects_capacity() -> None:
    clock = Clock()
    cache = NegativeCache(_config(max_entries=2), clock=clock)
    for name in ("a", "b", "c"):
        cache.put(name, error_code="MODEL_TIMEOUT", message="x")

    assert cache.get("a") is None
    assert cache.get("b") is not None
    assert cache.stats()["neg_evicted"] == 1


def test_forbidden_code_never_written() -> None:
    cache = _enabled()
    cache.put(KEY, error_code="ROLE_FORBIDDEN", message="x")

    assert cache.get(KEY) is None
    assert cache.stats()["neg_writes"] == 0


def test_disabled_cache_never_writes() -> None:
    cache = NegativeCache(NegativeCacheConfig())

    assert cache.put(KEY, error_code="MODEL_TIMEOUT", message="x") is False
    assert cache.get(KEY) is None


def test_allowlist_shrinking_invalidates_old_entries() -> None:
    clock = Clock()
    cache = NegativeCache(
        NegativeCacheConfig(enabled=True, error_allowlist=frozenset({"MODEL_TIMEOUT"})),
        clock=clock,
    )
    cache.put(KEY, error_code="MODEL_TIMEOUT", message="x")
    cache._config = NegativeCacheConfig(  # noqa: SLF001
        enabled=True, error_allowlist=frozenset({"MODEL_UNAVAILABLE"})
    )

    assert cache.get(KEY) is None


def test_negative_key_adds_namespace_only() -> None:
    assert negative_key(KEY) == f"neg:{KEY}"
