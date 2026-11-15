"""`stage + query + 隔离维度` 结果缓存（进程内 TTL + LRU）。

边界（对齐 spec §5.2 / §9.2）：
- 只缓存"已通过 schema 校验的结果"，不缓存 messages / Prompt / 原始响应；
- 关闭开关后完全不读写缓存，行为与未启用时一致；
- 键必须含 `model` 与 `prompt_version`，否则改 Prompt 会命中旧结果。
"""

from __future__ import annotations

import copy
import hashlib
import time
from collections import OrderedDict
from collections.abc import Callable
from dataclasses import dataclass

from lightweight.errors import LightweightError, LightweightErrorCode

DEFAULT_TTL_SECONDS = 600.0
DEFAULT_MAX_ENTRIES = 512


def normalize_query(query: str) -> str:
    """固定规则：去首尾空白、连续空白折叠、大小写归一。"""
    if not isinstance(query, str):
        raise LightweightError(LightweightErrorCode.CACHE_KEY_INVALID, detail="query")
    return " ".join(query.split()).casefold()


def make_key(
    *,
    stage: str,
    query: str,
    scope_digest: str,
    model: str,
    prompt_version: str,
) -> str:
    for name, value in (
        ("stage", stage),
        ("scope", scope_digest),
        ("model", model),
        ("prompt_version", prompt_version),
    ):
        if not isinstance(value, str) or not value.strip():
            raise LightweightError(
                LightweightErrorCode.CACHE_KEY_INVALID, detail=name
            )
    raw = "\x1f".join(
        (
            stage.strip(),
            normalize_query(query),
            scope_digest,
            model.strip(),
            prompt_version.strip(),
        )
    )
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


@dataclass(frozen=True, slots=True)
class CacheStats:
    hits: int = 0
    misses: int = 0
    evicted: int = 0
    expired: int = 0
    entries: int = 0

    @property
    def hit_rate(self) -> float:
        total = self.hits + self.misses
        return self.hits / total if total else 0.0


class ResultCache:
    def __init__(
        self,
        *,
        ttl_seconds: float = DEFAULT_TTL_SECONDS,
        max_entries: int = DEFAULT_MAX_ENTRIES,
        enabled: bool = True,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        if max_entries < 1:
            raise ValueError("max_entries must be >= 1")
        if ttl_seconds < 0:
            raise ValueError("ttl_seconds must be >= 0")
        self._ttl = ttl_seconds
        self._max = max_entries
        self._enabled = enabled
        self._clock = clock
        self._entries: OrderedDict[str, tuple[float, dict[str, object]]] = (
            OrderedDict()
        )
        self._hits = 0
        self._misses = 0
        self._evicted = 0
        self._expired = 0

    @property
    def enabled(self) -> bool:
        return self._enabled

    @property
    def ttl_seconds(self) -> float:
        return self._ttl

    @property
    def max_entries(self) -> int:
        return self._max

    def get(self, key: str) -> dict[str, object] | None:
        if not self._enabled or self._ttl == 0:
            return None
        entry = self._entries.get(key)
        if entry is None:
            self._misses += 1
            return None
        expires_at, payload = entry
        if self._clock() >= expires_at:
            del self._entries[key]
            self._expired += 1
            self._misses += 1
            return None
        self._entries.move_to_end(key)
        self._hits += 1
        # 深拷贝：缓存里的 plan 是嵌套结构，浅拷贝会让调用方原地改坏缓存。
        return copy.deepcopy(payload)

    def put(self, key: str, payload: dict[str, object]) -> bool:
        if not self._enabled or self._ttl == 0:
            return False
        if not isinstance(payload, dict) or not payload:
            raise LightweightError(
                LightweightErrorCode.CACHE_ENTRY_INVALID, detail="payload"
            )
        self._entries[key] = (self._clock() + self._ttl, copy.deepcopy(payload))
        self._entries.move_to_end(key)
        while len(self._entries) > self._max:
            self._entries.popitem(last=False)
            self._evicted += 1
        return True

    def clear(self) -> None:
        self._entries.clear()

    def stats(self) -> CacheStats:
        # 过期但还没被 get 摸到的条目不算"在册"：否则 entries 会虚高，
        # 报表里看着缓存很满、实际全过期。
        now = self._clock()
        live = sum(1 for expires_at, _ in self._entries.values() if now < expires_at)
        return CacheStats(
            hits=self._hits,
            misses=self._misses,
            evicted=self._evicted,
            expired=self._expired,
            entries=live,
        )


__all__ = [
    "DEFAULT_MAX_ENTRIES",
    "DEFAULT_TTL_SECONDS",
    "CacheStats",
    "ResultCache",
    "make_key",
    "normalize_query",
]
