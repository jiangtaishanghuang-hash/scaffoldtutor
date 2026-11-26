"""D4：接口契约守卫（api-contract.yaml 是唯一契约来源）。

铁律 22「契约三处一致」的可执行版本：
    实现（FastAPI 路由 / pydantic 模型） == 契约（api-contract.yaml） == 本测试

四个断言方向：
1. 路由集合完全相等（多一个端点、少一个端点都红）；
2. 每个组件 schema 的属性集合、必填集合与 pydantic 模型一致（别名按线上字段名比较）；
3. 每个 operation 都声明了成功响应体（或明确声明 text/event-stream）；
4. 契约中的枚举值与代码枚举一致（状态机不会悄悄多一个值）。

需要 PyYAML 才能跑（`pip install -r requirements-dev.txt`）；缺依赖时整组 skip，
不会误报绿：CI 里应把它当硬依赖。
"""

from __future__ import annotations

import inspect
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.routing import APIRoute

from api import schemas as api_schemas
from api.auth import schemas as auth_schemas
from api.main import app
from models import TurnStatus
from scheduler.enums import TurnEvent

CONTRACT_PATH = Path(__file__).resolve().parents[1] / "api-contract.yaml"

HTTP_METHODS = frozenset(
    {"get", "post", "put", "patch", "delete", "options", "head"}
)

# 契约里允许不挂 pydantic 模型的分量（枚举 / 纯字符串承载）
NON_MODEL_SCHEMAS = frozenset({"TurnStatus", "DivergenceReason"})


def _load_contract() -> dict[str, Any]:
    yaml = pytest.importorskip(
        "yaml", reason="需要 PyYAML：pip install -r requirements-dev.txt"
    )
    data = yaml.safe_load(CONTRACT_PATH.read_text(encoding="utf-8"))
    assert isinstance(data, dict), "契约文件必须是 YAML 映射"
    return data


def _contract_operations(contract: dict[str, Any]) -> set[tuple[str, str]]:
    operations: set[tuple[str, str]] = set()
    for path, item in contract.get("paths", {}).items():
        assert isinstance(item, dict), f"paths.{path} 必须是映射"
        for method in item:
            if method in HTTP_METHODS:
                operations.add((path, method.upper()))
    return operations


def _iter_api_routes(router: Any) -> Iterator[APIRoute]:
    """展开 FastAPI 的嵌套路由。

    FastAPI 0.159 起 include_router 会留下 `_IncludedRouter` 包装（内部持有
    `original_router`），直接遍历 app.routes 拿不到 APIRoute。
    """
    for route in getattr(router, "routes", []):
        inner = getattr(route, "original_router", None)
        if inner is not None:
            yield from _iter_api_routes(inner)
            continue
        if isinstance(route, APIRoute):
            yield route


def _app_operations() -> set[tuple[str, str]]:
    operations: set[tuple[str, str]] = set()
    for route in _iter_api_routes(app.router):
        for method in route.methods or ():
            operations.add((route.path, method.upper()))
    return operations


def _pydantic_registry() -> dict[str, type]:
    registry: dict[str, type] = {}
    for module in (api_schemas, auth_schemas):
        for name, value in inspect.getmembers(module, inspect.isclass):
            if name.startswith("_") or value.__module__ != module.__name__:
                continue
            if hasattr(value, "model_fields"):
                registry[name] = value
    return registry


def _wire_name(field_name: str, field: Any) -> str:
    alias = getattr(field, "alias", None)
    return alias if isinstance(alias, str) and alias else field_name


def _model_shape(model: type) -> tuple[set[str], set[str]]:
    properties: set[str] = set()
    required: set[str] = set()
    for name, field in getattr(model, "model_fields", {}).items():
        wire = _wire_name(name, field)
        properties.add(wire)
        if getattr(field, "is_required", lambda: False)():
            required.add(wire)
    return properties, required


def test_contract_is_openapi_31() -> None:
    contract = _load_contract()
    assert str(contract.get("openapi", "")).startswith("3.1"), "必须声明 OpenAPI 3.1"
    info = contract.get("info") or {}
    assert info.get("title"), "info.title 必填"
    assert info.get("version"), "info.version 必填"
    assert contract.get("paths"), "paths 不能为空"


def test_route_set_matches_contract_exactly() -> None:
    contract = _load_contract()
    expected = _contract_operations(contract)
    actual = _app_operations()

    missing_in_contract = sorted(actual - expected)
    missing_in_app = sorted(expected - actual)

    assert not missing_in_contract, (
        "这些端点已实现但契约里没有：" + _fmt(missing_in_contract)
    )
    assert not missing_in_app, (
        "这些端点在契约里写了但没实现：" + _fmt(missing_in_app)
    )


def test_component_schemas_match_pydantic_models() -> None:
    contract = _load_contract()
    components = contract.get("components", {}).get("schemas", {})
    registry = _pydantic_registry()

    checked = 0
    for name, schema in components.items():
        if name in NON_MODEL_SCHEMAS:
            continue
        model = registry.get(name)
        assert model is not None, f"契约组件 {name} 在代码里没有对应的 pydantic 模型"

        declared = set((schema.get("properties") or {}).keys())
        required = set(schema.get("required") or [])
        actual_props, actual_required = _model_shape(model)

        assert declared == actual_props, (
            f"{name} 属性集合与代码不一致：仅契约有 {sorted(declared - actual_props)}，"
            f"仅代码有 {sorted(actual_props - declared)}"
        )
        assert required == actual_required, (
            f"{name} 必填集合与代码不一致：仅契约标必填 {sorted(required - actual_required)}，"
            f"仅代码必填 {sorted(actual_required - required)}"
        )
        checked += 1

    assert checked >= 25, f"组件校验数量异常（{checked}），契约可能被截断"


def test_every_operation_declares_success_body() -> None:
    contract = _load_contract()
    problems: list[str] = []
    for path, item in contract["paths"].items():
        for method, operation in item.items():
            if method not in HTTP_METHODS:
                continue
            responses = operation.get("responses") or {}
            success = [code for code in responses if str(code).startswith("2")]
            if not success:
                problems.append(f"{method.upper()} {path}: 无 2xx 响应")
                continue
            for code in success:
                content = (responses[code] or {}).get("content")
                if not content:
                    problems.append(f"{method.upper()} {path}: {code} 无 content")
    assert not problems, "\n".join(problems)


def test_enum_values_match_code() -> None:
    contract = _load_contract()
    components = contract["components"]["schemas"]

    contract_turn_status = components["TurnStatus"]["enum"]
    assert contract_turn_status == [member.value for member in TurnStatus], (
        "契约 TurnStatus 与 models.TurnStatus 不一致"
    )

    contract_events = components["TurnEventItem"]["properties"]["type"]["enum"]
    assert contract_events == [member.value for member in TurnEvent], (
        "契约事件类型与 scheduler.enums.TurnEvent 不一致"
    )


def test_contract_validates_with_openapi_spec_validator() -> None:
    pytest.importorskip(
        "openapi_spec_validator",
        reason="需要 openapi-spec-validator：pip install -r requirements-dev.txt",
    )
    from openapi_spec_validator import validate

    contract = _load_contract()
    validate(contract)


def _fmt(items: list[tuple[str, str]]) -> str:
    return "; ".join(f"{method} {path}" for path, method in items)
