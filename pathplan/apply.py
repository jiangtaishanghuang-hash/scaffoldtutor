"""Create a validated-plan candidate from deterministic path actions."""

from __future__ import annotations

import hashlib
import json
from collections import defaultdict
from collections.abc import Sequence

from pathplan.enums import PathAction
from pathplan.models import PathActionItem
from plan.schema import Dependency, Plan, PlanNode


def build_personalized_plan(
    base: Plan, actions: Sequence[PathActionItem]
) -> Plan:
    """Apply safe skip/review actions while preserving dependency order.

    A ``skip`` action removes a mastered node and reconnects its retained
    predecessors to its retained successors. A ``review`` action inserts a
    same-whitelist review step immediately before the original node. Other
    actions keep the node as-is. The caller must run the regular plan validator
    before persisting the returned candidate.
    """
    action_by_ref: dict[str, PathAction] = {}
    for item in actions:
        try:
            action_by_ref[item.node_ref] = PathAction(item.action)
        except ValueError:
            # Unknown persisted action is never allowed to remove or duplicate
            # a plan node; leave that node on its ordinary path.
            continue
    removed = {
        node.node_id
        for node in base.nodes
        if action_by_ref.get(node.node_ref) is PathAction.SKIP
    }
    kept = [node for node in base.nodes if node.node_id not in removed]
    if not kept:
        raise ValueError("personalized plan must retain at least one node")

    incoming: dict[str, list[str]] = defaultdict(list)
    for dependency in base.dependencies:
        incoming[dependency.to_node].append(dependency.from_node)

    node_ids = {node.node_id for node in kept}
    dependencies: set[tuple[str, str]] = set()
    for node in kept:
        stack = list(incoming.get(node.node_id, ()))
        visited_removed: set[str] = set()
        while stack:
            parent = stack.pop()
            if parent in removed:
                if parent in visited_removed:
                    continue
                visited_removed.add(parent)
                stack.extend(incoming.get(parent, ()))
            elif parent in node_ids and parent != node.node_id:
                dependencies.add((parent, node.node_id))

    review_targets = {
        node.node_id
        for node in kept
        if action_by_ref.get(node.node_ref) is PathAction.REVIEW
    }
    checkpoint_targets = {
        node.node_id
        for node in kept
        if action_by_ref.get(node.node_ref) is PathAction.CHECKPOINT
    }
    new_nodes: list[PlanNode] = []
    review_id_for: dict[str, str] = {}
    checkpoint_id_for: dict[str, str] = {}
    used_ids = {node.node_id for node in kept}
    for node in kept:
        if node.node_id in review_targets:
            candidate = f"review-{node.node_id}"
            suffix = 2
            while candidate in used_ids:
                candidate = f"review-{node.node_id}-{suffix}"
                suffix += 1
            used_ids.add(candidate)
            review_id_for[node.node_id] = candidate
            new_nodes.append(
                PlanNode(
                    node_id=candidate,
                    node_ref=node.node_ref,
                    title=f"复习：{node.title or node.node_ref}"[:200],
                )
            )
        new_nodes.append(node)
        if node.node_id in checkpoint_targets:
            candidate = f"checkpoint-{node.node_id}"
            suffix = 2
            while candidate in used_ids:
                candidate = f"checkpoint-{node.node_id}-{suffix}"
                suffix += 1
            used_ids.add(candidate)
            checkpoint_id_for[node.node_id] = candidate
            new_nodes.append(
                PlanNode(
                    node_id=candidate,
                    node_ref=node.node_ref,
                    title=f"掌握检查点：{node.title or node.node_ref}"[:200],
                )
            )

    if review_targets or checkpoint_targets:
        redirected: set[tuple[str, str]] = set()
        for parent, child in dependencies:
            redirected.add(
                (checkpoint_id_for.get(parent, parent), review_id_for.get(child, child))
            )
        for node_id, review_id in review_id_for.items():
            redirected.add((review_id, node_id))
        for node_id, checkpoint_id in checkpoint_id_for.items():
            redirected.add((node_id, checkpoint_id))
        dependencies = redirected

    canonical = {
        "base_plan_id": base.plan_id,
        "nodes": [node.model_dump() for node in new_nodes],
        "dependencies": sorted([list(pair) for pair in dependencies]),
    }
    digest = hashlib.sha256(
        json.dumps(canonical, sort_keys=True, ensure_ascii=False).encode("utf-8")
    ).hexdigest()[:16]
    return Plan(
        plan_id=f"{base.plan_id}-personal-{digest}",
        nodes=new_nodes,
        dependencies=[
            Dependency(from_node=parent, to_node=child)
            for parent, child in sorted(dependencies)
        ],
    )
