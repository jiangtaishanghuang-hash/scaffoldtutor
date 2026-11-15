from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field


class PlanNode(BaseModel):
    model_config = ConfigDict(extra="forbid")

    node_id: str
    node_ref: str
    title: str | None = Field(default=None, max_length=200)


class Dependency(BaseModel):
    model_config = ConfigDict(extra="forbid")

    from_node: str
    to_node: str


class Plan(BaseModel):
    model_config = ConfigDict(extra="forbid")

    plan_id: str
    nodes: list[PlanNode]
    dependencies: list[Dependency] = Field(default_factory=list)