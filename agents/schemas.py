"""输出 schema 注册表：显式注册、可枚举、无默认兜底。"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

_REGISTRY: dict[str, type[BaseModel]] = {}


class ExampleOutput(BaseModel):
    """示例输出结构，仅用于加载与测试，不参与业务判定。"""

    model_config = ConfigDict(frozen=True, extra="forbid")

    summary: str = Field(min_length=1)
    status: Literal["ok", "needs_review"]


def register(name: str, model: type[BaseModel]) -> None:
    if not name or not name.strip():
        raise ValueError("schema name must not be blank")
    if not (isinstance(model, type) and issubclass(model, BaseModel)):
        raise ValueError("schema must be a pydantic model class")
    if name in _REGISTRY:
        raise ValueError(f"schema already registered: {name}")
    _REGISTRY[name] = model


def resolve(name: str) -> type[BaseModel] | None:
    """未命中返回 None，由调用方映射 OUTPUT_SCHEMA_UNKNOWN，禁止兜底。"""
    return _REGISTRY.get(name)


def registered_names() -> tuple[str, ...]:
    return tuple(sorted(_REGISTRY))


register("ExampleOutput", ExampleOutput)


__all__ = ["ExampleOutput", "register", "registered_names", "resolve"]