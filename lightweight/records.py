"""轻量化记录（独立 JSONL，不改 T7 的 `agent_calls.jsonl`）。

粒度差异：T7 记录"一次模型调用"，本记录"一次请求"（可能命中缓存、零调用）。
两者不得混算失败率分母，读取侧按 `turn_id + 时间窗` join。
"""

from __future__ import annotations

import json
import logging
from dataclasses import asdict, dataclass
from pathlib import Path

DEFAULT_LOG_PATH = "logs/lightweight_stats.jsonl"
SCHEMA_VERSION = 1

logger = logging.getLogger("lightweight.records")

CACHE_STATES = frozenset({"hit", "negative_hit", "miss", "skipped", "disabled"})
NEGATIVE_CACHE_STATES = frozenset({"off", "write", "hit", "skipped"})
STRUCTURED_MODES = frozenset({"native", "prompt_fallback"})
RESULTS = frozenset({"passed", "failed"})


@dataclass(frozen=True, slots=True)
class LightweightRecord:
    request_id: str
    turn_id: str
    stage: str
    agent_id: str
    tier: str
    model_id: str
    cache: str
    result: str
    structured_mode: str = "prompt_fallback"
    negative_cache: str = "off"
    model_calls: int = 0
    stage_source_digest: str = ""
    input_tokens: int | None = None
    output_tokens: int | None = None
    first_byte_ms: int | None = None
    duration_ms: int = 0
    error_code: str | None = None
    schema_version: int = SCHEMA_VERSION

    def __post_init__(self) -> None:
        if self.cache not in CACHE_STATES:
            raise ValueError(f"invalid cache state: {self.cache}")
        if self.result not in RESULTS:
            raise ValueError(f"invalid result: {self.result}")
        if self.structured_mode not in STRUCTURED_MODES:
            raise ValueError(f"invalid structured_mode: {self.structured_mode}")
        if self.negative_cache not in NEGATIVE_CACHE_STATES:
            raise ValueError(f"invalid negative_cache state: {self.negative_cache}")
        if self.result == "failed" and not self.error_code:
            raise ValueError("failed record requires error_code")
        if self.result == "passed" and self.error_code is not None:
            raise ValueError("passed record must not carry error_code")
        if self.cache in {"hit", "negative_hit"} and self.model_calls:
            raise ValueError("cache hit must not report model_calls")
        if self.cache == "hit" and self.result != "passed":
            raise ValueError("positive hit must be passed")
        if self.cache == "negative_hit":
            if self.result != "failed" or self.negative_cache != "hit":
                raise ValueError("negative hit must be failed with negative_cache=hit")
        for value in (self.input_tokens, self.output_tokens, self.first_byte_ms):
            if value is not None and value < 0:
                raise ValueError("token/ms metrics must be non-negative")
        if self.duration_ms < 0:
            raise ValueError("duration_ms must be non-negative")
        if self.model_calls < 0:
            raise ValueError("model_calls must be non-negative")

    def as_json(self) -> str:
        return json.dumps(asdict(self), ensure_ascii=False, sort_keys=True)


class JsonlRecorder:
    def __init__(self, path: str | Path = DEFAULT_LOG_PATH) -> None:
        self.path = Path(path)

    def record(self, entry: LightweightRecord) -> bool:
        """追加一条；写失败只返回 False，不影响请求结论。"""
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with self.path.open("a", encoding="utf-8") as handle:
                handle.write(entry.as_json() + "\n")
                handle.flush()
        except OSError as exc:
            logger.error("lightweight record write failed: %s", type(exc).__name__)
            return False
        return True


@dataclass(frozen=True, slots=True)
class AggregateStats:
    requests: int
    model_calls: int
    cache_hits: int
    cache_misses: int
    hit_rate: float


def aggregate(records: list[LightweightRecord]) -> AggregateStats:
    """由记录直接复算：命中率 = 命中 / (命中 + 未命中)。"""
    requests = len(records)
    hits = sum(1 for item in records if item.cache == "hit")
    misses = sum(1 for item in records if item.cache == "miss")
    model_calls = sum(item.model_calls for item in records)
    return AggregateStats(
        requests=requests,
        model_calls=model_calls,
        cache_hits=hits,
        cache_misses=misses,
        hit_rate=(hits / (hits + misses)) if (hits + misses) else 0.0,
    )


__all__ = [
    "CACHE_STATES",
    "DEFAULT_LOG_PATH",
    "AggregateStats",
    "JsonlRecorder",
    "LightweightRecord",
    "SCHEMA_VERSION",
    "aggregate",
]
