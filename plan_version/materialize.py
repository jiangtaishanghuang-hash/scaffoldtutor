"""把已落地的计划版本材料化成可执行图（steps）。

设计取舍：
- 只在回合还没有任何 step 时材料化。steps 承载执行进度
  （PENDING/RUNNING/DONE），换版本时整表重建会把学生已走过的路抹掉；
  "改计划而不丢进度"是后续提示阶梯卡（T12）的事。
- 只写 steps，不写 gates：`plan/schema.py` 的计划里没有闸门定义，
  凭空造 gate 只会得到假数据。`GATE_CREATED` 原语与 `gates.order_no`
  已经就位，等 T12 接入。
- 排序用 Kahn 拓扑序，同层按计划里的原始顺序出队，保证同样的计划
  材料化出同样的 order_no（可重放、可断言）。
"""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone

from pydantic import ValidationError

from plan.schema import Plan
from plan_version import store
from plan_version.enums import MaterializeReason
from plan_version.models import MaterializeOutcome
from scheduler.enums import TurnEvent
from scheduler.events import append_event_in_txn


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _outcome(
    turn_id: str,
    version: int | None,
    reason: MaterializeReason,
    steps_created: int = 0,
) -> MaterializeOutcome:
    return MaterializeOutcome(
        turn_id=turn_id,
        materialized=reason is MaterializeReason.MATERIALIZED,
        version=version,
        steps_created=steps_created,
        reason=reason,
    )


def _topological_node_ids(plan: Plan) -> list[str]:
    """Kahn 拓扑序；发现环就抛 ValueError（调用方转成 INVALID_PLAN）。"""
    position = {node.node_id: index for index, node in enumerate(plan.nodes)}
    indegree = {node.node_id: 0 for node in plan.nodes}
    outgoing: dict[str, list[str]] = {node.node_id: [] for node in plan.nodes}
    for dependency in plan.dependencies:
        outgoing[dependency.from_node].append(dependency.to_node)
        indegree[dependency.to_node] += 1

    ready = sorted(
        (node_id for node_id, degree in indegree.items() if degree == 0),
        key=position.__getitem__,
    )
    ordered: list[str] = []
    while ready:
        current = ready.pop(0)
        ordered.append(current)
        for successor in outgoing[current]:
            indegree[successor] -= 1
            if indegree[successor] == 0:
                ready.append(successor)
        ready.sort(key=position.__getitem__)

    if len(ordered) != len(indegree):
        raise ValueError("plan dependency graph contains a cycle")
    return ordered


def materialize_plan(
    conn: sqlite3.Connection,
    *,
    turn_id: str,
    version: int | None,
    plan_content: str,
    allow_rebuild: bool = False,
) -> MaterializeOutcome:
    """把计划版本的 JSON 内容材料化为 steps，并逐条写入 STEP_CREATED。

    ``allow_rebuild`` 为 F-A 开放：仅当该回合所有步骤仍是 PENDING 且
    从未出现 STEP_STARTED/STEP_COMPLETED 时，删掉旧 steps 按新版本重建；
    任一步骤已开始则保持 ALREADY_MATERIALIZED，不打断学生进度。
    """
    if not allow_rebuild and store.count_steps(conn, turn_id) > 0:
        return _outcome(turn_id, version, MaterializeReason.ALREADY_MATERIALIZED)

    try:
        raw = json.loads(plan_content)
    except (TypeError, ValueError):
        return _outcome(turn_id, version, MaterializeReason.INVALID_PLAN)
    if not isinstance(raw, dict):
        return _outcome(turn_id, version, MaterializeReason.INVALID_PLAN)

    try:
        plan = Plan.model_validate(raw)
    except ValidationError:
        return _outcome(turn_id, version, MaterializeReason.INVALID_PLAN)
    if not plan.nodes:
        return _outcome(turn_id, version, MaterializeReason.EMPTY_PLAN)

    try:
        ordered = _topological_node_ids(plan)
    except ValueError:
        return _outcome(turn_id, version, MaterializeReason.INVALID_PLAN)

    if allow_rebuild and store.count_steps(conn, turn_id) > 0:
        if not store.can_rebuild_steps(conn, turn_id):
            return _outcome(turn_id, version, MaterializeReason.ALREADY_MATERIALIZED)
        store.delete_steps(conn, turn_id)

    nodes = {node.node_id: node for node in plan.nodes}
    now = _utc_now()
    created = 0
    for order_no, node_id in enumerate(ordered, start=1):
        node = nodes[node_id]
        store.insert_step(
            conn,
            turn_id=turn_id,
            node_ref=node.node_ref,
            order_no=order_no,
            created_at=now,
        )
        # 一步一条事件：热力图与回放都要靠它还原"计划当时长什么样"，
        # 只材料化不写事件会让执行图在事件流里凭空出现。
        append_event_in_txn(
            conn,
            turn_id,
            TurnEvent.STEP_CREATED,
            {"order_no": order_no, "node_ref": node.node_ref},
        )
        created += 1
    return _outcome(
        turn_id, version, MaterializeReason.MATERIALIZED, steps_created=created
    )


__all__ = ["materialize_plan"]
