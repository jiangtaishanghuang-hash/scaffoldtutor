from __future__ import annotations

import logging
import sqlite3
from collections.abc import Callable
from datetime import datetime, timezone

from infra.db import get_connection
from plan_version import store
from plan_version.enums import ApplyReason, MaterializeReason
from plan_version.materialize import materialize_plan
from plan_version.models import ApplyOutcome

logger = logging.getLogger("plan_version.apply")

_TERMINAL_STATUSES = frozenset({"DONE", "FAILED"})


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def maybe_apply_pending(
    conn: sqlite3.Connection, turn_id: str
) -> ApplyOutcome:
    row = store.get_turn(conn, turn_id)
    if row is None:
        return ApplyOutcome(
            turn_id=turn_id,
            applied=False,
            version=None,
            previous_version=None,
            reason=ApplyReason.TURN_ABSENT,
        )
    previous = None if row["plan_version"] is None else int(row["plan_version"])
    if str(row["status"]) in _TERMINAL_STATUSES:
        return ApplyOutcome(
            turn_id=turn_id,
            applied=False,
            version=None,
            previous_version=previous,
            reason=ApplyReason.TURN_TERMINAL,
        )

    pending = store.get_pending(conn, turn_id)
    if pending is None:
        return ApplyOutcome(
            turn_id=turn_id,
            applied=False,
            version=None,
            previous_version=previous,
            reason=ApplyReason.NO_PENDING,
        )

    updated = store.apply_pending(conn, turn_id, pending.version, _utc_now())
    if updated != 1:
        return ApplyOutcome(
            turn_id=turn_id,
            applied=False,
            version=pending.version,
            previous_version=previous,
            reason=ApplyReason.ALREADY_APPLIED,
        )
    if store.set_turn_pointer(conn, turn_id, pending.version) != 1:
        raise sqlite3.Error(
            f"turn pointer update affected an unexpected number of rows: {turn_id}"
        )
    # 版本落地后立刻材料化执行图：否则 STEP_STARTED/STEP_COMPLETED 的
    # 状态机效果会因"没有这一步"直接 GUARD_FAILED，整条链路走不动。
    materialized = materialize_plan(
        conn,
        turn_id=turn_id,
        version=pending.version,
        plan_content=pending.plan_content,
        allow_rebuild=True,
    )
    if materialized.reason is MaterializeReason.EMPTY_PLAN:
        return ApplyOutcome(
            turn_id=turn_id,
            applied=True,
            version=pending.version,
            previous_version=previous,
            reason=ApplyReason.EMPTY_PLAN,
        )
    if materialized.reason is MaterializeReason.INVALID_PLAN:
        # 计划已入库、指针已更新，但内容材料化不了：库里可能是历史脏数据。
        # 留告警但不回滚版本落库，避免把"可审计"变成"应用失败即丢版本"。
        logger.warning(
            "plan version %s of turn %s could not be materialized",
            pending.version,
            turn_id,
        )
    return ApplyOutcome(
        turn_id=turn_id,
        applied=True,
        version=pending.version,
        previous_version=previous,
        reason=ApplyReason.APPLIED,
    )


def apply_pending_standalone(
    turn_id: str,
    conn_factory: Callable[[], sqlite3.Connection] = get_connection,
) -> ApplyOutcome:
    conn = conn_factory()
    try:
        conn.execute("BEGIN IMMEDIATE")
        try:
            outcome = maybe_apply_pending(conn, turn_id)
            conn.execute("COMMIT")
        except BaseException:
            if conn.in_transaction:
                conn.execute("ROLLBACK")
            raise
    finally:
        conn.close()
    return outcome