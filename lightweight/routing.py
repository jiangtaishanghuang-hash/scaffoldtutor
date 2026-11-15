"""`stage → 模型档位 → 实际模型标识` 的显式路由（T9 C1 / FR-LW-02）。

路由配置是仓库内的显式 JSON 文件（默认 `config/model_routing.json`），形状：

    {
      "tiers": {"small": "<model-id>", "large": "<model-id>"},
      "routes": [
        {"stage": "plan", "tier": "large"},
        {"stage": "hint", "tier": "small", "enabled": true}
      ]
    }

三条硬约束：

1. `stage` 的受控集合只来自 `lightweight.stages`，本模块不内置任何 stage 字面量，
   也拒绝配置里的 `stages: [...]`（spec §6.1-8）；
2. 只依据配置解析，档位或映射缺失一律 `ROUTE_CONFIG_INVALID`，不猜默认值；
3. 解析是纯函数：同一 stage + 同一配置永远得到同一 model_id（FR-LW-03）。
"""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from types import MappingProxyType

from lightweight.errors import LightweightError, LightweightErrorCode
from lightweight.stages import STAGE_ID_RE, StageCatalog

DEFAULT_CONFIG_PATH = Path("config") / "model_routing.json"

_CREDENTIAL_KEYS = frozenset(
    {"api_key", "apikey", "token", "secret", "password", "authorization"}
)
_TOP_KEYS = frozenset({"tiers", "routes"})
_ROUTE_KEYS = frozenset({"stage", "tier", "enabled"})


@dataclass(frozen=True, slots=True)
class Route:
    stage: str
    tier: str
    enabled: bool = True


@dataclass(frozen=True, slots=True)
class RoutingDecision:
    """一次路由的完整审计信息（FR-LW-05），不含任何凭证。"""

    stage: str
    tier: str
    model_id: str
    source: str = "config"

    def to_record(self) -> dict[str, str]:
        return {
            "stage": self.stage,
            "tier": self.tier,
            "model_id": self.model_id,
            "routing_source": self.source,
        }


class RoutingConfig:
    def __init__(
        self,
        tiers: Mapping[str, str],
        routes: Sequence[Route],
        *,
        source: str = "<memory>",
    ) -> None:
        if not tiers:
            raise _bad(source, "tiers must not be empty")
        self._tiers = MappingProxyType(dict(tiers))
        self._routes = {route.stage: route for route in routes}
        self._source = source

    @property
    def source(self) -> str:
        return self._source

    @property
    def tiers(self) -> Mapping[str, str]:
        return self._tiers

    @property
    def routes(self) -> tuple[Route, ...]:
        return tuple(self._routes[stage] for stage in sorted(self._routes))

    @property
    def digest(self) -> str:
        lines = [f"tier:{name}|{model}" for name, model in sorted(self._tiers.items())]
        lines += [
            f"route:{route.stage}|{route.tier}|{int(route.enabled)}"
            for route in self.routes
        ]
        return hashlib.sha256("\n".join(lines).encode("utf-8")).hexdigest()

    def route_for(self, stage: str) -> Route:
        route = self._routes.get(stage)
        if route is None:
            raise LightweightError(
                LightweightErrorCode.ROUTE_CONFIG_INVALID,
                detail=f"no route for stage: {stage}",
            )
        if not route.enabled:
            raise LightweightError(
                LightweightErrorCode.ROUTE_CONFIG_INVALID,
                detail=f"route disabled: {stage}",
            )
        return route

    def model_id_for(self, tier: str) -> str:
        model_id = self._tiers.get(tier)
        if model_id is None or _is_placeholder(model_id):
            raise _bad(self._source, f"tier not defined: {tier}")
        return model_id

    @classmethod
    def from_mapping(
        cls, data: object, *, source: str = "<memory>"
    ) -> RoutingConfig:
        if not isinstance(data, Mapping):
            raise _bad(source, "top-level must be a mapping")
        unknown = sorted(set(data) - _TOP_KEYS)
        if unknown:
            hint = " (stage sets belong to workflows/*.yaml, not here)" if (
                "stages" in unknown
            ) else ""
            raise _bad(source, f"unknown keys: {', '.join(unknown)}{hint}")
        _reject_credentials(data, source)

        tiers_raw = data.get("tiers")
        if not isinstance(tiers_raw, Mapping) or not tiers_raw:
            raise _bad(source, "tiers must be a non-empty mapping")
        tiers: dict[str, str] = {}
        for name, model_id in tiers_raw.items():
            if not isinstance(name, str) or not name:
                raise _bad(source, "tier name must be a non-empty string")
            if not isinstance(model_id, str) or not model_id.strip():
                raise _bad(source, f"tiers.{name} must be a non-empty string")
            tiers[name] = model_id.strip()

        routes_raw = data.get("routes")
        if not isinstance(routes_raw, list):
            raise _bad(source, "routes must be a list")
        routes: list[Route] = []
        seen: set[str] = set()
        for index, item in enumerate(routes_raw, start=1):
            route = _parse_route(item, index, source)
            if route.stage in seen:
                raise _bad(source, f"duplicate route for stage: {route.stage}")
            seen.add(route.stage)
            routes.append(route)
        return cls(tiers, routes, source=source)

    @classmethod
    def load(cls, path: str | Path = DEFAULT_CONFIG_PATH) -> RoutingConfig:
        config_path = Path(path)
        try:
            text = config_path.read_text(encoding="utf-8")
        except OSError:
            raise _bad(config_path.as_posix(), "config file unreadable") from None
        try:
            data = json.loads(text)
        except json.JSONDecodeError:
            raise _bad(config_path.as_posix(), "config is not valid JSON") from None
        return cls.from_mapping(data, source=config_path.as_posix())


class Router:
    """`stage` 校验（同源集合）+ 配置解析，两步都失败即拒绝调用。"""

    def __init__(self, catalog: StageCatalog, config: RoutingConfig) -> None:
        self._catalog = catalog
        self._config = config

    @property
    def catalog(self) -> StageCatalog:
        return self._catalog

    @property
    def config(self) -> RoutingConfig:
        return self._config

    @property
    def stage_source_digest(self) -> str:
        return self._catalog.digest

    @property
    def stage_source_refs(self) -> tuple[str, ...]:
        return self._catalog.refs

    def resolve(self, stage: object) -> RoutingDecision:
        spec = self._catalog.require(stage)
        route = self._config.route_for(spec.id)
        return RoutingDecision(
            stage=spec.id,
            tier=route.tier,
            model_id=self._config.model_id_for(route.tier),
        )


def _parse_route(item: object, index: int, source: str) -> Route:
    if not isinstance(item, Mapping):
        raise _bad(source, f"routes[{index}] must be a mapping")
    unknown = sorted(set(item) - _ROUTE_KEYS)
    if unknown:
        raise _bad(source, f"routes[{index}] unknown keys: {', '.join(unknown)}")
    stage = item.get("stage")
    if not isinstance(stage, str) or not STAGE_ID_RE.match(stage):
        raise _bad(source, f"routes[{index}].stage invalid")
    tier = item.get("tier")
    if not isinstance(tier, str) or not tier:
        raise _bad(source, f"routes[{index}].tier must be a non-empty string")
    enabled = item.get("enabled", True)
    if not isinstance(enabled, bool):
        raise _bad(source, f"routes[{index}].enabled must be a boolean")
    return Route(stage=stage, tier=tier, enabled=enabled)


_PLACEHOLDER_RE = re.compile(r"<.*>")


def _is_placeholder(model_id: object) -> bool:
    """占位值不算配置：`unset` / 空白 / `<model-id>` 一律视为未定义。"""
    if not isinstance(model_id, str):
        return False
    stripped = model_id.strip()
    if not stripped or stripped.casefold() == "unset":
        return True
    return _PLACEHOLDER_RE.fullmatch(stripped) is not None


def _reject_credentials(data: Mapping[object, object], source: str) -> None:
    for key, value in data.items():
        if isinstance(key, str) and key.casefold() in _CREDENTIAL_KEYS:
            raise _bad(source, f"credential field not allowed: {key}")
        if isinstance(value, Mapping):
            _reject_credentials(value, source)
        elif isinstance(value, str) and value.startswith("sk-"):
            raise _bad(source, "credential-looking value not allowed")


def _bad(source: str, detail: str) -> LightweightError:
    return LightweightError(
        LightweightErrorCode.ROUTE_CONFIG_INVALID,
        detail=f"{source}: {detail}",
    )
