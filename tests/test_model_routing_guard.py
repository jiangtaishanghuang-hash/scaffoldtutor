"""D2 守卫：占位档位必须视为未配置，缓存默认值保持 300s / 500 条。"""

from __future__ import annotations

import pytest

from lightweight.config import LightweightConfig
from lightweight.errors import LightweightError, LightweightErrorCode
from lightweight.routing import RoutingConfig

PLACEHOLDER_TIERS = [
    pytest.param(None, id="none"),
    pytest.param("", id="empty"),
    pytest.param("   ", id="blank"),
    pytest.param("<model-id>", id="angle-placeholder"),
    pytest.param("<x>", id="short-placeholder"),
    pytest.param("unset", id="unset"),
    pytest.param("UNSET", id="unset-uppercase"),
]

USABLE_MODEL_IDS = ["model-small", "my-unset-model", "<model>v2"]


def _config(value: object, *, source: str = "<memory>") -> RoutingConfig:
    return RoutingConfig({"small": value}, [], source=source)  # type: ignore[dict-item]


@pytest.mark.parametrize("value", PLACEHOLDER_TIERS)
def test_placeholder_tier_rejected(value: object) -> None:
    config = _config(value)
    with pytest.raises(LightweightError) as excinfo:
        config.model_id_for("small")

    exc = excinfo.value
    assert exc.code is LightweightErrorCode.ROUTE_CONFIG_INVALID
    detail = str(exc.detail)
    assert "tier not defined" in detail
    assert "small" in detail
    assert detail.startswith("<memory>: ")


def test_undefined_tier_name_rejected() -> None:
    config = RoutingConfig({"large": "model-large"}, [])
    with pytest.raises(LightweightError) as excinfo:
        config.model_id_for("small")

    exc = excinfo.value
    assert exc.code is LightweightErrorCode.ROUTE_CONFIG_INVALID
    assert "tier not defined: small" in str(exc.detail)


def test_error_detail_carries_config_source() -> None:
    config = _config("unset", source="config/model_routing.json")
    with pytest.raises(LightweightError) as excinfo:
        config.model_id_for("small")

    assert str(excinfo.value.detail) == (
        "config/model_routing.json: tier not defined: small"
    )


@pytest.mark.parametrize("value", USABLE_MODEL_IDS)
def test_configured_tier_returns_model_id(value: str) -> None:
    assert _config(value).model_id_for("small") == value


def test_cache_defaults_stay_300s_and_500_entries() -> None:
    config = LightweightConfig()
    assert config.cache_ttl_seconds == 300.0
    assert config.cache_max_entries == 500