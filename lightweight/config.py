"""T9 轻量化配置：16 个 `LW_*` 键的唯一读取点（X5 / tasks.md T2-1）。

约定（tasks.md §13.2「读取约定」）：

- 一律 `os.environ.get(键, 默认值)`，**不**经 `core/config.py`，也**不**在导入期
  缓存为全局常量——测试改完环境变量必须立即生效；
- 布尔非法、数值非法（非数字 / 负数 / 0）都回落到默认值并记入 `invalid_keys`，
  **不抛异常**；
- 唯一例外是负缓存白名单：出现非法值产出 `CACHE_CONFIG_INVALID`，由调用方
  关闭负缓存（回退「失败不缓存」），同样不中断请求；
- 路径型按「相对仓库根」解释，本模块只负责解析，不创建目录、不读文件。
"""

from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass, field, replace

from lightweight.errors import LightweightErrorCode

#: 负缓存白名单只允许这 5 个错误码（spec §5.2.1 #2~#6）。
ALLOWED_NEGATIVE_CODES: tuple[str, ...] = (
    "MODEL_TIMEOUT",
    "MODEL_UNAVAILABLE",
    "OUTPUT_SCHEMA_INVALID",
    "OUTPUT_UNSTRUCTURED",
    "AGENT_EXECUTION_FAILED",
)

_STRUCTURED_MODES = ("native", "text")
_TRUE = {"1", "true", "yes"}
_FALSE = {"0", "false", "no"}


@dataclass(frozen=True, slots=True)
class LightweightConfig:
    """16 个键解析后的只读视图；不合法项留在 `invalid_keys`。"""

    routing_enabled: bool = True
    route_config_path: str = "config/model_routing.json"
    stage_workflows_dir: str = "workflows"
    stage_skills_dir: str = "skills"
    stage_reload_on_request: bool = False
    cache_enabled: bool = True
    cache_ttl_seconds: float = 300.0
    cache_max_entries: int = 500
    negative_cache_enabled: bool = False
    negative_cache_ttl_seconds: int = 30
    negative_cache_max_entries: int = 100
    negative_cache_error_allowlist: tuple[str, ...] = ALLOWED_NEGATIVE_CODES
    structured_output_mode: str = "text"
    records_path: str = "logs/lightweight_calls.jsonl"
    stream_timeout_seconds: float = 15.0
    stream_chunk_max_chars: int = 120
    invalid_keys: tuple[str, ...] = field(default_factory=tuple)
    negative_config_error: str | None = None

    def with_invalid(self, *keys: str) -> LightweightConfig:
        merged = tuple(dict.fromkeys((*self.invalid_keys, *keys)))
        return replace(self, invalid_keys=merged)


def _raw(env: Mapping[str, str], key: str, default: str) -> str:
    value = env.get(key)
    return default if value is None else value.strip()


def _parse_bool(
    env: Mapping[str, str], key: str, default: bool, invalid: list[str]
) -> bool:
    raw = _raw(env, key, "1" if default else "0").lower()
    if raw in _TRUE:
        return True
    if raw in _FALSE:
        return False
    invalid.append(key)
    return default


def _parse_number(
    env: Mapping[str, str],
    key: str,
    default: int | float,
    invalid: list[str],
    *,
    integer: bool,
) -> int | float:
    raw = _raw(env, key, str(default))
    try:
        value = int(raw) if integer else float(raw)
    except ValueError:
        invalid.append(key)
        return default
    if value <= 0:
        invalid.append(key)
        return default
    return value


def _parse_path(
    env: Mapping[str, str], key: str, default: str, invalid: list[str]
) -> str:
    raw = _raw(env, key, default)
    if not raw:
        invalid.append(key)
        return default
    return raw


def _parse_allowlist(
    env: Mapping[str, str], key: str
) -> tuple[tuple[str, ...] | None, str | None]:
    raw = env.get(key)
    if raw is None:
        return ALLOWED_NEGATIVE_CODES, None
    codes = tuple(part.strip() for part in raw.split(",") if part.strip())
    if not codes:
        return ALLOWED_NEGATIVE_CODES, None
    if any(code not in ALLOWED_NEGATIVE_CODES for code in codes):
        return None, LightweightErrorCode.CACHE_CONFIG_INVALID.value
    return tuple(dict.fromkeys(codes)), None


def _parse_mode(
    env: Mapping[str, str], key: str, default: str, invalid: list[str]
) -> str:
    raw = _raw(env, key, default).lower()
    if raw in _STRUCTURED_MODES:
        return raw
    invalid.append(key)
    return default


def load_config(env: Mapping[str, str] | None = None) -> LightweightConfig:
    """解析全部 16 个键；任何单键非法都不影响其它键。"""
    source = os.environ if env is None else env
    invalid: list[str] = []

    routing_enabled = _parse_bool(source, "LW_ROUTING_ENABLED", True, invalid)
    route_config_path = _parse_path(
        source,
        "LW_ROUTE_CONFIG_PATH",
        "config/model_routing.json",
        invalid,
    )
    stage_workflows_dir = _parse_path(
        source, "LW_STAGE_WORKFLOWS_DIR", "workflows", invalid
    )
    stage_skills_dir = _parse_path(source, "LW_STAGE_SKILLS_DIR", "skills", invalid)
    stage_reload_on_request = _parse_bool(
        source, "LW_STAGE_RELOAD_ON_REQUEST", False, invalid
    )
    cache_enabled = _parse_bool(source, "LW_CACHE_ENABLED", True, invalid)
    cache_ttl_seconds = _parse_number(
        source, "LW_CACHE_TTL_SECONDS", 300.0, invalid, integer=False
    )
    cache_max_entries = _parse_number(
        source, "LW_CACHE_MAX_ENTRIES", 500, invalid, integer=True
    )
    negative_cache_enabled = _parse_bool(
        source, "LW_NEGATIVE_CACHE_ENABLED", False, invalid
    )
    negative_ttl = _parse_number(
        source, "LW_NEGATIVE_CACHE_TTL_SECONDS", 30, invalid, integer=True
    )
    negative_max = _parse_number(
        source, "LW_NEGATIVE_CACHE_MAX_ENTRIES", 100, invalid, integer=True
    )
    negative_allowlist, negative_error = _parse_allowlist(
        source, "LW_NEGATIVE_CACHE_ERROR_ALLOWLIST"
    )
    structured_output_mode = _parse_mode(
        source, "LW_STRUCTURED_OUTPUT_MODE", "text", invalid
    )
    records_path = _parse_path(
        source, "LW_RECORDS_PATH", "logs/lightweight_calls.jsonl", invalid
    )
    stream_timeout_seconds = _parse_number(
        source, "LW_STREAM_TIMEOUT_SECONDS", 15.0, invalid, integer=False
    )
    stream_chunk_max_chars = _parse_number(
        source, "LW_STREAM_CHUNK_MAX_CHARS", 120, invalid, integer=True
    )

    return LightweightConfig(
        routing_enabled=routing_enabled,
        route_config_path=route_config_path,
        stage_workflows_dir=stage_workflows_dir,
        stage_skills_dir=stage_skills_dir,
        stage_reload_on_request=stage_reload_on_request,
        cache_enabled=cache_enabled,
        cache_ttl_seconds=cache_ttl_seconds,
        cache_max_entries=cache_max_entries,
        negative_cache_enabled=negative_cache_enabled,
        # 上限 60（C4 硬约束）
        negative_cache_ttl_seconds=min(int(negative_ttl), 60),
        negative_cache_max_entries=min(int(negative_max), 500),
        negative_cache_error_allowlist=negative_allowlist or (),
        structured_output_mode=structured_output_mode,
        records_path=records_path,
        stream_timeout_seconds=float(stream_timeout_seconds),
        stream_chunk_max_chars=int(stream_chunk_max_chars),
        invalid_keys=tuple(dict.fromkeys(invalid)),
        negative_config_error=negative_error,
    )


def negative_cache_settings(
    config: LightweightConfig, *, positive_capacity: int
) -> tuple[bool, int, int, tuple[str, ...], str | None]:
    """把配置翻译成 `build_negative_cache()` 需要的参数（含 C4 上限与冲突检查）。

    `error` 非空表示配置非法：调用方应关闭负缓存，业务请求照常继续。
    """
    error = config.negative_config_error
    if not config.negative_cache_enabled:
        return False, config.negative_cache_ttl_seconds, config.negative_cache_max_entries, config.negative_cache_error_allowlist, error
    if config.negative_cache_max_entries > positive_capacity:
        return (
            False,
            config.negative_cache_ttl_seconds,
            config.negative_cache_max_entries,
            config.negative_cache_error_allowlist,
            LightweightErrorCode.CACHE_CONFIG_INVALID.value,
        )
    return (
        True,
        config.negative_cache_ttl_seconds,
        config.negative_cache_max_entries,
        config.negative_cache_error_allowlist,
        error,
    )


__all__ = [
    "ALLOWED_NEGATIVE_CODES",
    "LightweightConfig",
    "load_config",
    "negative_cache_settings",
]
