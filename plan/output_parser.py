"""模型输出的严格结构化解析与计划标识派生。"""

from __future__ import annotations

import json
import uuid
from dataclasses import dataclass
from enum import StrEnum

from pydantic import BaseModel, ConfigDict, ValidationError

from plan.schema import Dependency, PlanNode

UNSTRUCTURED_CATEGORY = "PLAN_OUTPUT_UNSTRUCTURED"
CONTRACT_CATEGORY = "PLAN_CONTRACT_VIOLATED"

_TOP_LEVEL_KEYS = frozenset({"nodes", "dependencies"})
_NODE_KEYS = frozenset({"node_id", "node_ref", "title"})
_DEPENDENCY_KEYS = frozenset({"from_node", "to_node"})


class ParseReason(StrEnum):
    EMPTY_OUTPUT = "EMPTY_OUTPUT"
    TRUNCATED_OUTPUT = "TRUNCATED_OUTPUT"
    NOT_JSON = "NOT_JSON"
    NOT_OBJECT = "NOT_OBJECT"
    EXTRA_KEY = "EXTRA_KEY"
    TYPE_MISMATCH = "TYPE_MISMATCH"
    EMPTY_NODES = "EMPTY_NODES"


_REASON_CATEGORY = {
    ParseReason.EMPTY_OUTPUT: UNSTRUCTURED_CATEGORY,
    ParseReason.TRUNCATED_OUTPUT: UNSTRUCTURED_CATEGORY,
    ParseReason.NOT_JSON: UNSTRUCTURED_CATEGORY,
    ParseReason.NOT_OBJECT: UNSTRUCTURED_CATEGORY,
    ParseReason.EXTRA_KEY: CONTRACT_CATEGORY,
    ParseReason.TYPE_MISMATCH: CONTRACT_CATEGORY,
    ParseReason.EMPTY_NODES: CONTRACT_CATEGORY,
}


class OutputParseError(Exception):
    def __init__(
        self,
        reason: ParseReason,
        *,
        location: str | None = None,
        detail: str = "",
    ) -> None:
        self.reason = reason
        self.category = _REASON_CATEGORY[reason]
        self.location = location
        self.detail = detail
        super().__init__(f"{reason.value}: {detail}" if detail else reason.value)


class PlanDraft(BaseModel):
    model_config = ConfigDict(extra="forbid")

    nodes: list[PlanNode]
    dependencies: list[Dependency] = []


@dataclass(frozen=True, slots=True)
class ParsedDraft:
    draft: PlanDraft
    node_count: int
    dependency_count: int


def _format_loc(loc: tuple) -> str | None:
    parts: list[str] = []
    for part in loc:
        if isinstance(part, int):
            if parts:
                parts[-1] += f"[{part}]"
            else:
                parts.append(str(part))
        else:
            parts.append(str(part))
    return ".".join(parts) or None


def _first_extra(container: dict, allowed: frozenset[str]) -> str | None:
    extra = sorted(set(container) - allowed)
    return extra[0] if extra else None


def assert_no_extra_keys(raw: object) -> None:
    if not isinstance(raw, dict):
        return

    extra = _first_extra(raw, _TOP_LEVEL_KEYS)
    if extra is not None:
        raise OutputParseError(
            ParseReason.EXTRA_KEY,
            location=extra,
            detail="unexpected top-level field",
        )

    nodes = raw.get("nodes")
    if isinstance(nodes, list):
        for index, node in enumerate(nodes):
            if not isinstance(node, dict):
                continue
            extra = _first_extra(node, _NODE_KEYS)
            if extra is not None:
                raise OutputParseError(
                    ParseReason.EXTRA_KEY,
                    location=f"nodes[{index}].{extra}",
                    detail="unexpected node field",
                )

    dependencies = raw.get("dependencies")
    if isinstance(dependencies, list):
        for index, dependency in enumerate(dependencies):
            if not isinstance(dependency, dict):
                continue
            extra = _first_extra(dependency, _DEPENDENCY_KEYS)
            if extra is not None:
                raise OutputParseError(
                    ParseReason.EXTRA_KEY,
                    location=f"dependencies[{index}].{extra}",
                    detail="unexpected dependency field",
                )


def parse_model_output(
    text: str,
    finish_reason: str | None = None,
) -> ParsedDraft:
    if not isinstance(text, str) or not text.strip():
        raise OutputParseError(ParseReason.EMPTY_OUTPUT, detail="empty output")

    if finish_reason == "length":
        raise OutputParseError(
            ParseReason.TRUNCATED_OUTPUT,
            detail="output truncated",
        )

    try:
        raw = json.loads(text)
    except (json.JSONDecodeError, TypeError) as exc:
        raise OutputParseError(ParseReason.NOT_JSON, detail="not json") from exc

    if not isinstance(raw, dict):
        raise OutputParseError(ParseReason.NOT_OBJECT, detail="not an object")

    assert_no_extra_keys(raw)

    try:
        draft = PlanDraft.model_validate(raw)
    except ValidationError as exc:
        errors = exc.errors()
        loc = _format_loc(errors[0].get("loc", ())) if errors else None
        raise OutputParseError(
            ParseReason.TYPE_MISMATCH,
            location=loc,
            detail="field type mismatch",
        ) from exc

    if not draft.nodes:
        raise OutputParseError(
            ParseReason.EMPTY_NODES,
            location="nodes",
            detail="plan has no nodes",
        )

    return ParsedDraft(
        draft=draft,
        node_count=len(draft.nodes),
        dependency_count=len(draft.dependencies),
    )


def derive_plan_id(
    turn_id: str,
    goal: str,
    whitelist: frozenset[str],
    plan_version: int,
) -> str:
    goal_normalized = " ".join(goal.strip().split())
    allowed = ",".join(sorted(whitelist))
    key = f"{turn_id}|{goal_normalized}|{allowed}|{plan_version}"
    return "pl-" + uuid.uuid5(uuid.NAMESPACE_URL, key).hex[:24]