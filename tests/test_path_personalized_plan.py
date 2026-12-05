from __future__ import annotations

import pytest

from pathplan.apply import build_personalized_plan
from pathplan.enums import PathAction
from pathplan.models import PathActionItem
from plan.schema import Dependency, Plan, PlanNode
from plan.validator import validate_plan


def _action(node_ref: str, action: PathAction) -> PathActionItem:
    return PathActionItem(
        node_ref=node_ref,
        title=node_ref,
        action=action,
        level="mastered" if action is PathAction.SKIP else "needs_review",
        reason="test",
    )


def test_skip_removes_mastered_node_and_reconnects_dependencies() -> None:
    base = Plan(
        plan_id="base",
        nodes=[
            PlanNode(node_id="n1", node_ref="a", title="A"),
            PlanNode(node_id="n2", node_ref="b", title="B"),
            PlanNode(node_id="n3", node_ref="c", title="C"),
        ],
        dependencies=[
            Dependency(from_node="n1", to_node="n2"),
            Dependency(from_node="n2", to_node="n3"),
        ],
    )

    result = build_personalized_plan(
        base, [_action("b", PathAction.SKIP)]
    )

    assert [node.node_ref for node in result.nodes] == ["a", "c"]
    assert [(dep.from_node, dep.to_node) for dep in result.dependencies] == [
        ("n1", "n3")
    ]
    assert validate_plan(result.model_dump(), {"a", "b", "c"}).ok


def test_review_inserts_same_whitelist_step_before_original() -> None:
    base = Plan(
        plan_id="base",
        nodes=[
            PlanNode(node_id="n1", node_ref="a", title="A"),
            PlanNode(node_id="n2", node_ref="b", title="B"),
        ],
        dependencies=[Dependency(from_node="n1", to_node="n2")],
    )

    result = build_personalized_plan(
        base, [_action("b", PathAction.REVIEW)]
    )

    assert [node.node_id for node in result.nodes] == ["n1", "review-n2", "n2"]
    assert [(dep.from_node, dep.to_node) for dep in result.dependencies] == [
        ("n1", "review-n2"),
        ("review-n2", "n2"),
    ]
    assert validate_plan(result.model_dump(), {"a", "b"}).ok


def test_checkpoint_keeps_main_node_and_gates_its_successor() -> None:
    base = Plan(
        plan_id="base",
        nodes=[
            PlanNode(node_id="n1", node_ref="a", title="A"),
            PlanNode(node_id="n2", node_ref="b", title="B"),
            PlanNode(node_id="n3", node_ref="c", title="C"),
        ],
        dependencies=[
            Dependency(from_node="n1", to_node="n2"),
            Dependency(from_node="n2", to_node="n3"),
        ],
    )

    result = build_personalized_plan(base, [_action("b", PathAction.CHECKPOINT)])

    assert [node.node_id for node in result.nodes] == [
        "n1",
        "n2",
        "checkpoint-n2",
        "n3",
    ]
    assert {(dep.from_node, dep.to_node) for dep in result.dependencies} == {
        ("n1", "n2"),
        ("n2", "checkpoint-n2"),
        ("checkpoint-n2", "n3"),
    }
    assert "checkpoint" in result.nodes[2].node_id
    assert "B" in (result.nodes[2].title or "")
    assert validate_plan(result.model_dump(), {"a", "b", "c"}).ok


def test_skip_multiple_nodes_preserves_reachable_predecessors() -> None:
    base = Plan(
        plan_id="base",
        nodes=[PlanNode(node_id=f"n{i}", node_ref=str(i)) for i in range(1, 5)],
        dependencies=[
            Dependency(from_node="n1", to_node="n2"),
            Dependency(from_node="n2", to_node="n3"),
            Dependency(from_node="n3", to_node="n4"),
        ],
    )

    result = build_personalized_plan(
        base,
        [_action("2", PathAction.SKIP), _action("3", PathAction.SKIP)],
    )

    assert [node.node_ref for node in result.nodes] == ["1", "4"]
    assert [(dep.from_node, dep.to_node) for dep in result.dependencies] == [
        ("n1", "n4")
    ]
    assert validate_plan(result.model_dump(), {"1", "2", "3", "4"}).ok


def test_cannot_skip_every_node() -> None:
    base = Plan(
        plan_id="base",
        nodes=[PlanNode(node_id="n1", node_ref="a")],
    )

    with pytest.raises(ValueError, match="retain at least one node"):
        build_personalized_plan(base, [_action("a", PathAction.SKIP)])
