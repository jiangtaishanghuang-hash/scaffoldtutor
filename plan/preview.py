"""计划预览组装与确定性拓扑序推导（纯函数、无副作用）。"""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict

from plan.schema import Dependency, Plan, PlanNode


class PlanPreview(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    plan_id: str
    plan_version: int
    nodes: list[PlanNode]
    dependencies: list[Dependency]
    execution_order: list[str]
    validated: bool
    attempts_used: int


def _stable_topological_order(plan: Plan) -> list[str]:
    node_ids = [node.node_id for node in plan.nodes]
    position = {node_id: index for index, node_id in enumerate(node_ids)}
    indegree = {node_id: 0 for node_id in node_ids}
    adjacency: dict[str, list[str]] = {node_id: [] for node_id in node_ids}

    for dependency in plan.dependencies:
        if dependency.from_node not in indegree or dependency.to_node not in indegree:
            raise ValueError("dependency references an unknown node")
        adjacency[dependency.from_node].append(dependency.to_node)
        indegree[dependency.to_node] += 1

    ready = [node_id for node_id in node_ids if indegree[node_id] == 0]
    order: list[str] = []

    while ready:
        ready.sort(key=position.__getitem__)
        current = ready.pop(0)
        order.append(current)
        for following in adjacency[current]:
            indegree[following] -= 1
            if indegree[following] == 0:
                ready.append(following)

    if len(order) != len(node_ids):
        raise ValueError("plan is not a DAG")

    return order


def build_preview(plan: Plan, attempts_used: int) -> PlanPreview:
    return PlanPreview(
        plan_id=plan.plan_id,
        plan_version=1,
        nodes=list(plan.nodes),
        dependencies=list(plan.dependencies),
        execution_order=_stable_topological_order(plan),
        validated=True,
        attempts_used=attempts_used,
    )