"""T9 路由：显式路由配置 + 同源 stage 集合。"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from lightweight.errors import LightweightError, LightweightErrorCode
from lightweight.routing import Route, RoutingConfig, Router
from lightweight.stages import StageCatalog, StageSpec

CATALOG = StageCatalog(
    [
        StageSpec(id="plan", title="计划生成", order=1),
        StageSpec(id="hint", title="提示生成", order=2),
    ]
)

CONFIG = {
    "tiers": {"small": "model-small", "large": "model-large"},
    "routes": [
        {"stage": "plan", "tier": "large"},
        {"stage": "hint", "tier": "small"},
    ],
}


def _router(data: object = CONFIG) -> Router:
    return Router(CATALOG, RoutingConfig.from_mapping(data))


def test_resolve_returns_configured_model() -> None:
    decision = _router().resolve("plan")

    assert decision.stage == "plan"
    assert decision.tier == "large"
    assert decision.model_id == "model-large"
    assert decision.source == "config"


def test_resolve_is_deterministic() -> None:
    router = _router()

    assert {router.resolve("hint").model_id for _ in range(5)} == {"model-small"}


def test_decision_record_has_four_audit_fields() -> None:
    record = _router().resolve("hint").to_record()

    assert record == {
        "stage": "hint",
        "tier": "small",
        "model_id": "model-small",
        "routing_source": "config",
    }


@pytest.mark.parametrize("stage", ["", "unknown"])
def test_stage_outside_catalog_rejected(stage: str) -> None:
    with pytest.raises(LightweightError) as excinfo:
        _router().resolve(stage)

    assert excinfo.value.code is LightweightErrorCode.ROUTE_STAGE_INVALID


def test_empty_catalog_rejects_known_stage() -> None:
    router = Router(StageCatalog([]), RoutingConfig.from_mapping(CONFIG))

    with pytest.raises(LightweightError) as excinfo:
        router.resolve("plan")

    assert excinfo.value.code is LightweightErrorCode.ROUTE_STAGE_INVALID


def test_missing_route_rejected() -> None:
    data = {"tiers": CONFIG["tiers"], "routes": [{"stage": "plan", "tier": "large"}]}

    with pytest.raises(LightweightError) as excinfo:
        _router(data).resolve("hint")

    assert excinfo.value.code is LightweightErrorCode.ROUTE_CONFIG_INVALID


def test_undefined_tier_rejected() -> None:
    data = {"tiers": {"large": "model-large"}, "routes": CONFIG["routes"]}

    with pytest.raises(LightweightError) as excinfo:
        _router(data).resolve("hint")

    assert excinfo.value.code is LightweightErrorCode.ROUTE_CONFIG_INVALID
    assert "tier not defined" in str(excinfo.value.detail)


def test_disabled_route_rejected() -> None:
    data = {
        "tiers": CONFIG["tiers"],
        "routes": [{"stage": "plan", "tier": "large", "enabled": False}],
    }

    with pytest.raises(LightweightError) as excinfo:
        _router(data).resolve("plan")

    assert excinfo.value.code is LightweightErrorCode.ROUTE_CONFIG_INVALID


@pytest.mark.parametrize(
    "data",
    [
        {},
        {"tiers": {}, "routes": []},
        {"tiers": {"small": ""}, "routes": []},
        {"tiers": CONFIG["tiers"], "routes": "plan"},
        {"tiers": CONFIG["tiers"], "routes": [{"stage": "plan"}]},
        {"tiers": CONFIG["tiers"], "routes": [{"stage": "Plan", "tier": "large"}]},
        {"tiers": CONFIG["tiers"], "routes": [{"stage": "plan", "tier": "large", "x": 1}]},
        {"tiers": CONFIG["tiers"], "routes": [{"stage": "plan", "tier": "large", "enabled": "yes"}]},
        {"tiers": CONFIG["tiers"], "routes": [{"stage": "plan", "tier": "large"}] * 2},
        {"stages": [{"id": "plan"}], "tiers": CONFIG["tiers"], "routes": []},
        {"tiers": {"small": "sk-live-123"}, "routes": []},
        {"tiers": {"small": "m"}, "routes": [], "api_key": "x"},
    ],
)
def test_invalid_configs_rejected(data: object) -> None:
    with pytest.raises(LightweightError) as excinfo:
        RoutingConfig.from_mapping(data)

    assert excinfo.value.code is LightweightErrorCode.ROUTE_CONFIG_INVALID


def test_forbidden_stages_key_mentions_ownership() -> None:
    data = {"stages": [], "tiers": CONFIG["tiers"], "routes": []}

    with pytest.raises(LightweightError) as excinfo:
        RoutingConfig.from_mapping(data)

    assert "workflows" in str(excinfo.value.detail)


def test_loads_config_file(tmp_path: Path) -> None:
    path = tmp_path / "routing.json"
    path.write_text(json.dumps(CONFIG), encoding="utf-8")

    config = RoutingConfig.load(path)

    assert config.tiers["large"] == "model-large"
    assert config.source.endswith("routing.json")
    assert Router(CATALOG, config).resolve("plan").model_id == "model-large"


def test_missing_or_broken_file_rejected(tmp_path: Path) -> None:
    with pytest.raises(LightweightError):
        RoutingConfig.load(tmp_path / "absent.json")

    broken = tmp_path / "broken.json"
    broken.write_text("{not json", encoding="utf-8")
    with pytest.raises(LightweightError) as excinfo:
        RoutingConfig.load(broken)

    assert excinfo.value.code is LightweightErrorCode.ROUTE_CONFIG_INVALID


def test_digest_changes_with_routes_but_not_order() -> None:
    first = RoutingConfig.from_mapping(CONFIG)
    reordered = RoutingConfig.from_mapping(
        {
            "tiers": CONFIG["tiers"],
            "routes": list(reversed(CONFIG["routes"])),
        }
    )
    changed = RoutingConfig.from_mapping(
        {"tiers": {"small": "m2", "large": "model-large"}, "routes": CONFIG["routes"]}
    )

    assert first.digest == reordered.digest
    assert first.digest != changed.digest
    assert len(first.digest) == 64


def test_router_exposes_stage_source_digest_and_refs() -> None:
    router = Router(CATALOG, RoutingConfig.from_mapping(CONFIG))

    assert router.stage_source_digest == CATALOG.digest
    assert router.stage_source_refs == ()


def test_routes_sorted_by_stage() -> None:
    config = RoutingConfig.from_mapping(CONFIG)

    assert config.routes == (
        Route(stage="hint", tier="small"),
        Route(stage="plan", tier="large"),
    )
