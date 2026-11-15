"""T9 轻量化运行时（分批落地）。

已交付：错误码、隔离维度、结果缓存、轻量化记录。
未交付（见 spec §9.1 的阻塞项）：`stage` 同源读取（等 `workflows/*.yaml`）、
模型路由、结构化输出约束、SSE、前后对比表。
"""

from __future__ import annotations

from lightweight.cache import (
    CacheStats,
    ResultCache,
    make_key,
    normalize_query,
)
from lightweight.errors import LightweightError, LightweightErrorCode
from lightweight.records import (
    AggregateStats,
    JsonlRecorder,
    LightweightRecord,
    aggregate,
)
from lightweight.scope import Scope, build_scope, scope_digest

__all__ = [
    "AggregateStats",
    "CacheStats",
    "JsonlRecorder",
    "LightweightError",
    "LightweightErrorCode",
    "LightweightRecord",
    "ResultCache",
    "Scope",
    "aggregate",
    "build_scope",
    "make_key",
    "normalize_query",
    "scope_digest",
]
