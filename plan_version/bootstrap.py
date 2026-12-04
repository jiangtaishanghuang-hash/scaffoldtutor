from __future__ import annotations

import json
import logging
import sqlite3
import uuid
from collections.abc import Mapping
from datetime import datetime, timezone

from plan_version import store
from plan_version.enums import (
    ApplyReason,
    ContentState,
    MaterializeReason,
    PlanVersionSource,
    PlanVersionStatus,
)
from plan_version.materialize import materialize_plan
from plan_version.models import ApplyOutcome
from scheduler.enums import TurnEvent
from scheduler.events import append_event_in_txn

logger = logging.getLogger("plan_version.bootstrap")


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _encode(payload: Mapping[str, object]) -> tuple[str, ContentState]:
    nodes = payload.get("nodes")
    dependencies = payload.get("dependencies")
    if isinstance(nodes, list) and isinstance(dependencies, list):
        content = {
            "plan_id": payload.get("plan_id"),
            "nodes": nodes,
            "dependencies": dependencies,
        }
        return json.dumps(content, ensure_ascii=False), ContentState.COMPLETE
    metadata = {
        "plan_id": payload.get("plan_id"),
        "nodes": [],
        "dependencies": [],
    }
    return json.dumps(metadata, ensure_ascii=False), ContentState.METADATA_ONLY


def bootstrap_initial_version(
    conn: sqlite3.Connection,
    turn_id: str,
    payload: Mapping[str, object],
) -> ApplyOutcome:
    try:
        existing = store.list_versions(conn, turn_id)
        turn = store.get_turn(conn, turn_id)
    except sqlite3.OperationalError:
        return ApplyOutcome(
            turn_id=turn_id,
            applied=False,
            version=None,
            previous_version=None,
            reason=ApplyReason.STORAGE_SKIPPED,
        )
    if turn is None:
        return ApplyOutcome(
            turn_id=turn_id,
            applied=False,
            version=None,
            previous_version=None,
            reason=ApplyReason.TURN_ABSENT,
        )
    pointer = None if turn["plan_version"] is None else int(turn["plan_version"])
    if existing or pointer is not None:
        return ApplyOutcome(
            turn_id=turn_id,
            applied=False,
            version=None,
            previous_version=pointer,
            reason=ApplyReason.ALREADY_APPLIED,
        )

    plan_content, content_state = _encode(payload)
    now = _utc_now()
    store.insert_version(
        conn,
        turn_id=turn_id,
        version=1,
        status=PlanVersionStatus.APPLIED,
        source=PlanVersionSource.INITIAL,
        plan_content=plan_content,
        content_state=content_state,
        reason=None,
        created_by="system",
        created_at=now,
        applied_at=now,
    )
    if store.set_turn_pointer(conn, turn_id, 1) != 1:
        raise sqlite3.Error(
            f"turn pointer update affected an unexpected number of rows: {turn_id}"
        )
    if bool(payload.get("require_plan_approval")):
        # 计划级门禁：先只登记版本，执行图等教师放行后再材料化。
        # 事件里带上 PLAN_APPROVAL 标记，回放与在线看到同一事实。
        gate_id = str(uuid.uuid4())
        conn.execute(
            "INSERT INTO gates (gate_id, turn_id, state, order_no, submitted_at, "
            "payload_ref, gate_kind) VALUES (?, ?, 'PENDING_GATE', 0, NULL, ?, "
            "'PLAN_APPROVAL')",
            (
                gate_id,
                turn_id,
                json.dumps({"kind": "PLAN_APPROVAL"}, ensure_ascii=False),
            ),
        )
        append_event_in_txn(
            conn,
            turn_id,
            TurnEvent.GATE_CREATED,
            {"order_no": 0, "gate_id": gate_id},
        )
        return ApplyOutcome(
            turn_id=turn_id,
            applied=True,
            version=1,
            previous_version=None,
            reason=ApplyReason.APPLIED,
        )
    # 初始版本同样要材料化：执行图是计划落地的投影，只登记版本不建 steps，
    # 学生点"开始这一步"会因为没有这一步直接 GUARD_FAILED。
    materialized = materialize_plan(
        conn, turn_id=turn_id, version=1, plan_content=plan_content
    )
    if materialized.reason is MaterializeReason.INVALID_PLAN:
        logger.warning(
            "initial plan version of turn %s could not be materialized", turn_id
        )
    return ApplyOutcome(
        turn_id=turn_id,
        applied=True,
        version=1,
        previous_version=None,
        reason=(
            ApplyReason.EMPTY_PLAN
            if materialized.reason is MaterializeReason.EMPTY_PLAN
            else ApplyReason.APPLIED
        ),
    )