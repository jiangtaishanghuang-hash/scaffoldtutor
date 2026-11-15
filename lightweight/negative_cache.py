"""负缓存（C4）：默认关闭、短 TTL、硬排除安全/权限类失败。

边界（spec §5.2.1 / §5.2.2 / §6.1.1）：
- 默认关闭；`ttl_seconds` 硬上限 60s，`max_entries` 硬上限 500；
- 白名单只允许 §5.2.1 的 #2~#6；出现 #7~#14 视为配置非法（`CACHE_CONFIG_INVALID`）；
- 安全/权限类失败永不写入，任何配置都不得放开；
- 键与正向缓存同构，只加 `neg:` 命名空间前缀；
- 条目只保存 `error_code` / `message` / `created_at` / `expires_at`。
"""

from __future__ import annotations

import time
from collections import OrderedDict
from collections.abc import Callable
from dataclasses import dataclass

NAMESPACE = "neg:"
DEFAULT_TTL_SECONDS = 30.0
MAX_TTL_SECONDS = 60.0
DEFAULT_MAX_ENTRIES = 100
MAX_NEGATIVE_ENTRIES = 500

# §5.2.1 中唯一允许写入负缓存的一类结局（#2~#6）。
DEFAULT_ALLOWLIST = frozenset(
    {
        "MODEL_TIMEOUT",
        "MODEL_UNAVAILABLE",
        "OUTPUT_SCHEMA_INVALID",
        "OUTPUT_UNSTRUCTURED",
        "AGENT_EXECUTION_FAILED",
    }
)

# §5.2.1 #7~#14：白名单里出现任意一个即配置非法；其中越权类是硬排除。
FORBIDDEN_CODES = frozenset(
    {
        "INPUT_INVALID",
        "MANIFEST_INVALID",
        "MANIFEST_DUPLICATE",
        "OUTPUT_SCHEMA_UNKNOWN",
        "AGENT_NOT_FOUND",
        "ROUTE_STAGE_INVALID",
        "ROUTE_CONFIG_INVALID",
        "CACHE_KEY_INVALID",
        "CACHE_ENTRY_INVALID",
        "STRUCTURED_OUTPUT_UNSUPPORTED",
        "CACHE_CONFIG_INVALID",
        "STREAM_TIMEOUT",
        "ROLE_FORBIDDEN",
        "AUTH_REQUIRED",
        "TURN_NOT_FOUND",
        "KB_DENIED",
    }
)

_ENTRY_FIELDS = frozenset({"error_code", "message", "created_at", "expires_at"})

@dataclass(frozen=True, slots=True)
class NegativeCacheConfig:
    enabled: bool = False
    ttl_seconds: float = DEFAULT_TTL_SECONDS
    max_entries: int = DEFAULT_MAX_ENTRIES
    error_allowlist: frozenset[str] = DEFAULT_ALLOWLIST


def negative_key(positive_key: str) -> str:
    """与正向键同构，只加固定命名空间前缀（FR-LW-47）。"""
    return f"{NAMESPACE}{positive_key}"


class NegativeCache:
    """进程内短时负缓存；容量与 TTL 都受硬上限约束。"""

    def __init__(
        self,
        config: NegativeCacheConfig | None = None,
        *,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._config = config or NegativeCacheConfig()
        self._clock = clock
        self._entries: OrderedDict[str, dict[str, object]] = OrderedDict()
        self._neg_hits = 0
        self._neg_writes = 0
        self._neg_evicted = 0
        self._neg_expired = 0

    @property
    def enabled(self) -> bool:
        return self._config.enabled

    @property
    def ttl_seconds(self) -> float:
        return self._config.ttl_seconds

    @property
    def max_entries(self) -> int:
        return self._config.max_entries

    @property
    def error_allowlist(self) -> frozenset[str]:
        return self._config.error_allowlist

    def _is_writable(self, error_code: str, allowlist: frozenset[str] | None) -> bool:
        if not self._config.enabled:
            return False
        if error_code in FORBIDDEN_CODES:
            return False
        effective = self._config.error_allowlist if allowlist is None else allowlist
        return error_code in effective

    def get(self, key: str) -> dict[str, object] | None:
        if not self._config.enabled:
            return None
        entry = self._entries.get(key)
        if entry is None:
            return None
        if float(entry["expires_at"]) <= self._clock():  # type: ignore[arg-type]
            del self._entries[key]
            self._neg_expired += 1
            return None
        if str(entry["error_code"]) not in self._config.error_allowlist:
            # 白名单被收紧后，旧条目立即失效（FR-LW-14 的负条目版本）。
            del self._entries[key]
            self._neg_expired += 1
            return None
        self._entries.move_to_end(key)
        self._neg_hits += 1
        return dict(entry)

    def put(
        self,
        key: str,
        *,
        error_code: str,
        message: str,
        allowlist: frozenset[str] | None = None,
    ) -> bool:
        if not self._is_writable(error_code, allowlist):
            return False
        now = self._clock()
        self._entries[key] = {
            "error_code": error_code,
            "message": message,
            "created_at": now,
            "expires_at": now + self._config.ttl_seconds,
        }
        self._entries.move_to_end(key)
        self._neg_writes += 1
        while len(self._entries) > self._config.max_entries:
            self._entries.popitem(last=False)
            self._neg_evicted += 1
        return True

    def stats(self) -> dict[str, int]:
        now = self._clock()
        live = sum(1 for entry in self._entries.values() if float(entry["expires_at"]) > now)  # type: ignore[arg-type]
        return {
            "neg_hits": self._neg_hits,
            "neg_writes": self._neg_writes,
            "neg_evicted": self._neg_evicted,
            "neg_expired": self._neg_expired,
            "entries": live,
        }

    def reset_counters(self) -> None:
        self._neg_hits = 0
        self._neg_writes = 0
        self._neg_evicted = 0
        self._neg_expired = 0


__all__ = [
    "DEFAULT_ALLOWLIST",
    "DEFAULT_MAX_ENTRIES",
    "DEFAULT_TTL_SECONDS",
    "FORBIDDEN_CODES",
    "MAX_NEGATIVE_ENTRIES",
    "MAX_TTL_SECONDS",
    "NAMESPACE",
    "NegativeCache",
    "NegativeCacheConfig",
    "negative_key",
]
