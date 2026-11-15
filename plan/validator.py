from __future__ import annotations

from collections import defaultdict
from enum import StrEnum

from pydantic import BaseModel, ValidationError

from plan.schema import Plan


class PlanErrorCode(StrEnum):
    PLAN_SCHEMA_INVALID = "PLAN_SCHEMA_INVALID"
    NODE_FIELD_INVALID = "NODE_FIELD_INVALID"
    DEPENDENCY_FIELD_INVALID = "DEPENDENCY_FIELD_INVALID"
    PLAN_EMPTY = "PLAN_EMPTY"
    NODE_ID_BLANK = "NODE_ID_BLANK"
    NODE_ID_DUPLICATE = "NODE_ID_DUPLICATE"
    NODE_REF_BLANK = "NODE_REF_BLANK"
    NODE_REF_UNKNOWN = "NODE_REF_UNKNOWN"
    DEPENDENCY_DANGLING = "DEPENDENCY_DANGLING"
    DEPENDENCY_SELF_LOOP = "DEPENDENCY_SELF_LOOP"
    DEPENDENCY_DUPLICATE = "DEPENDENCY_DUPLICATE"
    DEPENDENCY_CYCLE = "DEPENDENCY_CYCLE"
    CONFIG_EMPTY_WHITELIST = "CONFIG_EMPTY_WHITELIST"


class PlanValidationError(BaseModel):
    code: PlanErrorCode
    detail: str
    location: str | None = None


class ValidatorConfigError(Exception):
    def __init__(self, message: str) -> None:
        super().__init__(message)


class ValidationResult(BaseModel):
    ok: bool
    plan: Plan | None = None
    error: PlanValidationError | None = None


_STRUCT_DETAILS = {
    PlanErrorCode.PLAN_SCHEMA_INVALID: "plan schema is invalid",
    PlanErrorCode.NODE_FIELD_INVALID: "node field is invalid",
    PlanErrorCode.DEPENDENCY_FIELD_INVALID: "dependency field is invalid",
}


def _format_loc(loc: tuple) -> str:
    parts: list[str] = []
    for part in loc:
        if isinstance(part, int):
            if parts:
                parts[-1] += f"[{part}]"
            else:
                parts.append(str(part))
        else:
            parts.append(str(part))
    return ".".join(parts)


def _classify_loc(loc: tuple) -> PlanErrorCode:
    if loc and loc[0] == "nodes":
        return PlanErrorCode.NODE_FIELD_INVALID if len(loc) >= 2 else PlanErrorCode.PLAN_SCHEMA_INVALID
    if loc and loc[0] == "dependencies":
        return PlanErrorCode.DEPENDENCY_FIELD_INVALID if len(loc) >= 2 else PlanErrorCode.PLAN_SCHEMA_INVALID
    return PlanErrorCode.PLAN_SCHEMA_INVALID


def _fail(code: PlanErrorCode, detail: str, location: str | None = None) -> ValidationResult:
    return ValidationResult(
        ok=False,
        error=PlanValidationError(code=code, detail=detail, location=location),
    )


def _has_cycle(adj: dict[str, list[str]]) -> bool:
    color: dict[str, int] = {}

    def dfs(u: str) -> bool:
        color[u] = 1
        for v in adj.get(u, []):
            if color.get(v, 0) == 1:
                return True
            if color.get(v, 0) == 0 and dfs(v):
                return True
        color[u] = 2
        return False

    for u in adj:
        if color.get(u, 0) == 0 and dfs(u):
            return True
    return False


def validate_plan(raw: object, whitelist: set[str] | None) -> ValidationResult:
    try:
        plan = Plan.model_validate(raw)
    except ValidationError as exc:
        errors = exc.errors()
        loc: tuple = errors[0].get("loc", ()) if errors else ()
        code = _classify_loc(loc)
        return _fail(code, _STRUCT_DETAILS[code], _format_loc(loc))

    if not plan.nodes:
        return _fail(
            PlanErrorCode.PLAN_EMPTY,
            "plan must contain at least one node",
            "nodes",
        )

    if whitelist is None:
        raise ValidatorConfigError("node whitelist is required but not provided")

    normalized_whitelist = {item for item in whitelist if item.strip()}
    if not normalized_whitelist:
        return _fail(
            PlanErrorCode.CONFIG_EMPTY_WHITELIST,
            "node whitelist must not be empty",
            "workflow",
        )

    for index, node in enumerate(plan.nodes):
        if not node.node_id.strip():
            return _fail(
                PlanErrorCode.NODE_ID_BLANK,
                "node_id must not be blank",
                f"nodes[{index}]",
            )

    seen_ids: set[str] = set()
    for index, node in enumerate(plan.nodes):
        if node.node_id in seen_ids:
            return _fail(
                PlanErrorCode.NODE_ID_DUPLICATE,
                "node_id must be unique within a plan",
                f"nodes[{index}]",
            )
        seen_ids.add(node.node_id)

    for index, node in enumerate(plan.nodes):
        if not node.node_ref.strip():
            return _fail(
                PlanErrorCode.NODE_REF_BLANK,
                "node_ref must not be blank",
                f"nodes[{index}]",
            )

    for index, node in enumerate(plan.nodes):
        if node.node_ref not in normalized_whitelist:
            return _fail(
                PlanErrorCode.NODE_REF_UNKNOWN,
                "node_ref is not in the whitelist",
                f"nodes[{index}]",
            )

    node_ids: set[str] = {node.node_id for node in plan.nodes}

    for dep in plan.dependencies:
        if dep.from_node not in node_ids or dep.to_node not in node_ids:
            return _fail(
                PlanErrorCode.DEPENDENCY_DANGLING,
                "dependency references a non-existent node",
                f"dependency from={dep.from_node!r} to={dep.to_node!r}",
            )

    for dep in plan.dependencies:
        if dep.from_node == dep.to_node:
            return _fail(
                PlanErrorCode.DEPENDENCY_SELF_LOOP,
                "dependency must not reference itself",
                f"dependency from={dep.from_node!r} to={dep.to_node!r}",
            )

    seen_pairs: set[tuple[str, str]] = set()
    for dep in plan.dependencies:
        pair = (dep.from_node, dep.to_node)
        if pair in seen_pairs:
            return _fail(
                PlanErrorCode.DEPENDENCY_DUPLICATE,
                "duplicate dependency",
                f"dependency from={dep.from_node!r} to={dep.to_node!r}",
            )
        seen_pairs.add(pair)

    adjacency: dict[str, list[str]] = defaultdict(list)
    for dep in plan.dependencies:
        adjacency[dep.from_node].append(dep.to_node)

    if _has_cycle(dict(adjacency)):
        return _fail(
            PlanErrorCode.DEPENDENCY_CYCLE,
            "dependencies must not form a cycle",
        )

    return ValidationResult(ok=True, plan=plan)