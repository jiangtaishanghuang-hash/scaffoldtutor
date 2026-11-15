"""T9 配置解析（tasks.md T2-1）：16 个 LW_* 键的合法/非法/缺失三组输入。"""

from __future__ import annotations

import pytest

from lightweight.config import (
    ALLOWED_NEGATIVE_CODES,
    LightweightConfig,
    load_config,
    negative_cache_settings,
)

KEYS = (
    "LW_ROUTING_ENABLED",
    "LW_ROUTE_CONFIG_PATH",
    "LW_STAGE_WORKFLOWS_DIR",
    "LW_STAGE_SKILLS_DIR",
    "LW_STAGE_RELOAD_ON_REQUEST",
    "LW_CACHE_ENABLED",
    "LW_CACHE_TTL_SECONDS",
    "LW_CACHE_MAX_ENTRIES",
    "LW_NEGATIVE_CACHE_ENABLED",
    "LW_NEGATIVE_CACHE_TTL_SECONDS",
    "LW_NEGATIVE_CACHE_MAX_ENTRIES",
    "LW_NEGATIVE_CACHE_ERROR_ALLOWLIST",
    "LW_STRUCTURED_OUTPUT_MODE",
    "LW_RECORDS_PATH",
    "LW_STREAM_TIMEOUT_SECONDS",
    "LW_STREAM_CHUNK_MAX_CHARS",
)

LEGAL = {
    "LW_ROUTING_ENABLED": "0",
    "LW_ROUTE_CONFIG_PATH": "config/custom.json",
    "LW_STAGE_WORKFLOWS_DIR": "wf",
    "LW_STAGE_SKILLS_DIR": "sk",
    "LW_STAGE_RELOAD_ON_REQUEST": "1",
    "LW_CACHE_ENABLED": "0",
    "LW_CACHE_TTL_SECONDS": "12.5",
    "LW_CACHE_MAX_ENTRIES": "64",
    "LW_NEGATIVE_CACHE_ENABLED": "1",
    "LW_NEGATIVE_CACHE_TTL_SECONDS": "45",
    "LW_NEGATIVE_CACHE_MAX_ENTRIES": "50",
    "LW_NEGATIVE_CACHE_ERROR_ALLOWLIST": "MODEL_TIMEOUT,OUTPUT_SCHEMA_INVALID",
    "LW_STRUCTURED_OUTPUT_MODE": "native",
    "LW_RECORDS_PATH": "logs/x.jsonl",
    "LW_STREAM_TIMEOUT_SECONDS": "5",
    "LW_STREAM_CHUNK_MAX_CHARS": "80",
}

ILLEGAL = {
    "LW_ROUTING_ENABLED": "maybe",
    "LW_ROUTE_CONFIG_PATH": "   ",
    "LW_STAGE_WORKFLOWS_DIR": "",
    "LW_STAGE_SKILLS_DIR": " ",
    "LW_STAGE_RELOAD_ON_REQUEST": "on",
    "LW_CACHE_ENABLED": "nope",
    "LW_CACHE_TTL_SECONDS": "-3",
    "LW_CACHE_MAX_ENTRIES": "0",
    "LW_NEGATIVE_CACHE_ENABLED": "2",
    "LW_NEGATIVE_CACHE_TTL_SECONDS": "abc",
    "LW_NEGATIVE_CACHE_MAX_ENTRIES": "-1",
    "LW_NEGATIVE_CACHE_ERROR_ALLOWLIST": "MODEL_TIMEOUT,ROLE_FORBIDDEN",
    "LW_STRUCTURED_OUTPUT_MODE": "json",
    "LW_RECORDS_PATH": "",
    "LW_STREAM_TIMEOUT_SECONDS": "0",
    "LW_STREAM_CHUNK_MAX_CHARS": "x",
}

DEFAULTS = LightweightConfig()


def test_all_16_keys_have_defaults_without_env() -> None:
    config = load_config({})
    assert config.invalid_keys == ()
    assert config.negative_config_error is None
    assert config.routing_enabled is True
    assert config.cache_enabled is True
    assert config.cache_ttl_seconds == 300.0
    assert config.cache_max_entries == 500
    assert config.negative_cache_enabled is False
    assert config.negative_cache_ttl_seconds == 30
    assert config.negative_cache_max_entries == 100
    assert config.negative_cache_error_allowlist == ALLOWED_NEGATIVE_CODES
    assert config.structured_output_mode == "text"
    assert config.stream_timeout_seconds == 15.0
    assert config.stream_chunk_max_chars == 120
    assert len(KEYS) == 16
    assert set(DEFAULTS.__slots__) - {"invalid_keys", "negative_config_error"} == {
        key.removeprefix("LW_").lower() for key in KEYS
    }


@pytest.mark.parametrize("key", KEYS)
def test_legal_value_is_applied(key: str) -> None:
    config = load_config({key: LEGAL[key]})
    field_name = key.removeprefix("LW_").lower()
    assert key not in config.invalid_keys
    assert getattr(config, field_name) == _expected(field_name, LEGAL[key])


@pytest.mark.parametrize("key", KEYS)
def test_illegal_value_falls_back_and_records_key(key: str) -> None:
    config = load_config({key: ILLEGAL[key]})
    field_name = key.removeprefix("LW_").lower()
    if key == "LW_NEGATIVE_CACHE_ERROR_ALLOWLIST":
        assert config.negative_config_error == "CACHE_CONFIG_INVALID"
        assert config.negative_cache_error_allowlist == ()
        return
    assert key in config.invalid_keys
    assert getattr(config, field_name) == getattr(DEFAULTS, field_name)


@pytest.mark.parametrize("key", KEYS)
def test_missing_value_uses_default(key: str) -> None:
    config = load_config({})
    field_name = key.removeprefix("LW_").lower()
    assert getattr(config, field_name) == getattr(DEFAULTS, field_name)


def _expected(field_name: str, raw: str) -> object:
    if field_name in {"routing_enabled", "cache_enabled", "negative_cache_enabled"}:
        return raw == "1"
    if field_name == "stage_reload_on_request":
        return True
    if field_name in {"cache_ttl_seconds", "stream_timeout_seconds"}:
        return float(raw)
    if field_name in {
        "cache_max_entries",
        "negative_cache_ttl_seconds",
        "negative_cache_max_entries",
        "stream_chunk_max_chars",
    }:
        return int(raw)
    if field_name == "negative_cache_error_allowlist":
        return ("MODEL_TIMEOUT", "OUTPUT_SCHEMA_INVALID")
    return raw


def test_boolean_variants_are_case_insensitive() -> None:
    for raw in ("1", "true", "TRUE", "yes", "Yes"):
        assert load_config({"LW_CACHE_ENABLED": raw}).cache_enabled is True
    for raw in ("0", "false", "FALSE", "no", "No"):
        assert load_config({"LW_CACHE_ENABLED": raw}).cache_enabled is False


def test_negative_ttl_is_clamped_to_sixty() -> None:
    config = load_config({"LW_NEGATIVE_CACHE_TTL_SECONDS": "900"})
    assert config.negative_cache_ttl_seconds == 60
    assert "LW_NEGATIVE_CACHE_TTL_SECONDS" not in config.invalid_keys


def test_allowlist_is_deduplicated_and_whitespace_tolerant() -> None:
    config = load_config(
        {"LW_NEGATIVE_CACHE_ERROR_ALLOWLIST": " MODEL_TIMEOUT , MODEL_TIMEOUT "}
    )
    assert config.negative_cache_error_allowlist == ("MODEL_TIMEOUT",)
    assert config.negative_config_error is None


def test_empty_allowlist_falls_back_to_default() -> None:
    config = load_config({"LW_NEGATIVE_CACHE_ERROR_ALLOWLIST": " , "})
    assert config.negative_cache_error_allowlist == ALLOWED_NEGATIVE_CODES


def test_env_is_read_at_call_time_not_import_time(monkeypatch) -> None:
    monkeypatch.setenv("LW_CACHE_MAX_ENTRIES", "7")
    assert load_config().cache_max_entries == 7
    monkeypatch.setenv("LW_CACHE_MAX_ENTRIES", "8")
    assert load_config().cache_max_entries == 8


def test_negative_cache_settings_disable_when_exceeding_positive_capacity() -> None:
    config = load_config(
        {"LW_NEGATIVE_CACHE_ENABLED": "1", "LW_NEGATIVE_CACHE_MAX_ENTRIES": "500"}
    )
    enabled, ttl, capacity, allowlist, error = negative_cache_settings(
        config, positive_capacity=100
    )
    assert enabled is False
    assert error == "CACHE_CONFIG_INVALID"
    assert (ttl, capacity, allowlist) == (
        30,
        500,
        ALLOWED_NEGATIVE_CODES,
    )


def test_negative_cache_settings_pass_through_when_valid() -> None:
    config = load_config(
        {
            "LW_NEGATIVE_CACHE_ENABLED": "1",
            "LW_NEGATIVE_CACHE_TTL_SECONDS": "20",
            "LW_NEGATIVE_CACHE_MAX_ENTRIES": "40",
            "LW_NEGATIVE_CACHE_ERROR_ALLOWLIST": "MODEL_TIMEOUT",
        }
    )
    assert negative_cache_settings(config, positive_capacity=100) == (
        True,
        20,
        40,
        ("MODEL_TIMEOUT",),
        None,
    )


def test_disabled_negative_cache_reports_disabled_even_with_bad_allowlist() -> None:
    config = load_config(
        {"LW_NEGATIVE_CACHE_ERROR_ALLOWLIST": "ROLE_FORBIDDEN"}
    )
    enabled, _, _, _, error = negative_cache_settings(config, positive_capacity=100)
    assert enabled is False
    assert error == "CACHE_CONFIG_INVALID"
