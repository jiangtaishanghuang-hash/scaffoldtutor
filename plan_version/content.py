from __future__ import annotations

import json
import os
import sqlite3
from typing import Any

from plan.schema import Plan
from plan.validator import ValidatorConfigError, validate_plan
from plan_version import store
from plan_version.enums import ContentState
from plan_version.errors import PlanVersionError, PlanVersionErrorCode
from plan_version.models import PlanDiff, PlanVersionRecord

WHITELIST_ENV = "PLAN_NODE_WHITELIST"


def encode(plan: Plan) -> str:
    return json.dumps(plan.model_dump(), ensure_ascii=False)


def decode(raw: str) -> tuple[Plan | None, ContentState]:
    try:
        payload = json.loads(raw)
        plan = Plan.model_validate(payload)
    except Exception:
        return None, ContentState.METADATA_ONLY
    return plan, ContentState.COMPLETE


def _request_refs(raw_plan: object) -> set[str]:
    if not isinstance(raw_plan, dict):
        return set()
    nodes = raw_plan.get("nodes")
    if not isinstance(nodes, list):
        return set()
    refs: set[str] = set()
    for node in nodes:
        if isinstance(node, dict):
            ref = node.get("node_ref")
            if isinstance(ref, str) and ref.strip():
                refs.add(ref.strip())
    return refs


def derive_whitelist(
    conn: sqlite3.Connection, turn_id: str, request_plan: object
) -> tuple[set[str], str]:
    configured = os.environ.get(WHITELIST_ENV, "")
    from_config = {
        item.strip() for item in configured.split(",") if item.strip()
    }
    if from_config:
        return from_config, "config"

    from_versions: set[str] = set()
    for record in store.list_versions(conn, turn_id):
        plan, state = decode(record.plan_content)
        if state is not ContentState.COMPLETE or plan is None:
            continue
        from_versions.update(
            node.node_ref.strip() for node in plan.nodes if node.node_ref.strip()
        )
    if from_versions:
        return from_versions, "versions"

    rows = conn.execute(
        "SELECT DISTINCT node_ref FROM steps "
        "WHERE turn_id = ? AND node_ref IS NOT NULL",
        (turn_id,),
    ).fetchall()
    from_steps = {
        str(row["node_ref"]).strip()
        for row in rows
        if str(row["node_ref"]).strip()
    }
    if from_steps:
        return from_steps, "steps"

    return _request_refs(request_plan), "request"


def validate(raw_plan: object, whitelist: set[str]) -> Plan:
    try:
        result = validate_plan(raw_plan, whitelist)
    except ValidatorConfigError as exc:
        raise PlanVersionError(
            PlanVersionErrorCode.PLAN_CHANGE_INVALID
        ) from exc
    if not result.ok or result.plan is None:
        raise PlanVersionError(PlanVersionErrorCode.PLAN_CHANGE_INVALID)
    return result.plan


def _node_view(node: Any) -> dict[str, object]:
    return {
        "node_id": node.node_id,
        "node_ref": node.node_ref,
        "title": node.title,
    }


def diff(
    from_record: PlanVersionRecord, to_record: PlanVersionRecord
) -> PlanDiff:

    from_plan, from_state = decode(from_record.plan_content)
    to_plan, to_state = decode(to_record.plan_content)
    if (
        from_record.content_state is not ContentState.COMPLETE
        or to_record.content_state is not ContentState.COMPLETE
        or from_state is not ContentState.COMPLETE
        or to_state is not ContentState.COMPLETE
        or from_plan is None
        or to_plan is None
    ):
        return PlanDiff(
            from_version=from_record.version,
            to_version=to_record.version,
            available=False,
            summary={
                "node_added": 0,
                "node_removed": 0,
                "node_modified": 0,
                "dependency_added": 0,
                "dependency_removed": 0,
            },
        )

    from_nodes = {node.node_id: node for node in from_plan.nodes}
    to_nodes = {node.node_id: node for node in to_plan.nodes}

    added_ids = sorted(set(to_nodes) - set(from_nodes))
    removed_ids = sorted(set(from_nodes) - set(to_nodes))
    common_ids = sorted(set(from_nodes) & set(to_nodes))

    node_added = tuple(_node_view(to_nodes[node_id]) for node_id in added_ids)
    node_removed = tuple(
        _node_view(from_nodes[node_id]) for node_id in removed_ids
    )

    modified: list[dict[str, object]] = []
    for node_id in common_ids:
        before = from_nodes[node_id]
        after = to_nodes[node_id]
        changes: dict[str, dict[str, object]] = {}
        if before.node_ref != after.node_ref:
            changes["node_ref"] = {"from": before.node_ref, "to": after.node_ref}
        if before.title != after.title:
            changes["title"] = {"from": before.title, "to": after.title}
        if changes:
            modified.append({"node_id": node_id, "changes": changes})

    from_deps = {
        (dep.from_node, dep.to_node) for dep in from_plan.dependencies
    }
    to_deps = {(dep.from_node, dep.to_node) for dep in to_plan.dependencies}
    dependency_added = tuple(
        {"from_node": pair[0], "to_node": pair[1]}
        for pair in sorted(to_deps - from_deps)
    )
    dependency_removed = tuple(
        {"from_node": pair[0], "to_node": pair[1]}
        for pair in sorted(from_deps - to_deps)
    )

    return PlanDiff(
        from_version=from_record.version,
        to_version=to_record.version,
        available=True,
        node_added=node_added,
        node_removed=node_removed,
        node_modified=tuple(modified),
        dependency_added=dependency_added,
        dependency_removed=dependency_removed,
        summary={
            "node_added": len(node_added),
            "node_removed": len(node_removed),
            "node_modified": len(modified),
            "dependency_added": len(dependency_added),
            "dependency_removed": len(dependency_removed),
        },
    )