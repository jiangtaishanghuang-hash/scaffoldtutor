"""非迁移事件的统一写入点（STEP_CREATED / GATE_CREATED / HINT_SHOWN / GATE_REJECTED）。

这四类事件只记录事实，不改变回合状态，因此不能走 `engine.apply_event`
（那里必须先 `lookup` 到一条迁移）。但事件序号与 `turns.seq` 是同一套：
每条事件占一个 seq，`turns.seq` 等于"已写入事件数"。这里的两个入口都保证
"插事件 + 推进 seq" 在同一事务内完成，重放（`scheduler/resume.py`）才认为一致。

`append_event_in_txn` 供已在事务中的调用方（计划材料化）复用；
`append_event` 是自带事务的独立入口（提示、闸门驳回等请求路径）。
"""

from __future__ import annotations

import json
import sqlite3
import uuid
from collections.abc import Callable, Mapping
from datetime import datetime, timezone

from infra.db import get_connection
from scheduler.enums import NON_TRANSITION_EVENTS, SchedulerErrorCode, TurnEvent
from scheduler.errors import SchedulerError
from scheduler.payloads import parse
from scheduler.transitions import normalize_event_type


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _require_non_transition(event: TurnEvent) -> None:
    if event not in NON_TRANSITION_EVENTS:
        raise SchedulerError(
            SchedulerErrorCode.INVALID_TRANSITION,
            message=f"{event} changes turn state; use scheduler.engine.apply_event",
        )


def append_event_in_txn(
    conn: sqlite3.Connection,
    turn_id: str,
    event_type: TurnEvent | str,
    payload: Mapping[str, object],
    *,
    event_id: str | None = None,
    created_at: str | None = None,
) -> int:
    """在调用方事务内追加一条非迁移事件，返回新的事件序号（= 新的 turns.seq）。"""
    event = normalize_event_type(event_type)
    _require_non_transition(event)
    parsed = parse(event, payload)

    row = conn.execute(
        "SELECT seq FROM turns WHERE turn_id = ?", (turn_id,)
    ).fetchone()
    if row is None:
        raise SchedulerError(SchedulerErrorCode.INVALID_TRANSITION, turn_id=turn_id)
    current = int(row["seq"])
    seq = current + 1
    now = created_at or _utc_now()
    conn.execute(
        "INSERT INTO events (event_id, turn_id, type, payload, seq, created_at) "
        "VALUES (?, ?, ?, ?, ?, ?)",
        (
            event_id or str(uuid.uuid4()),
            turn_id,
            str(event),
            json.dumps(parsed.model_dump(), ensure_ascii=False),
            seq,
            now,
        ),
    )
    cursor = conn.execute(
        "UPDATE turns SET seq = ?, updated_at = ? WHERE turn_id = ? AND seq = ?",
        (seq, now, turn_id, current),
    )
    if cursor.rowcount != 1:
        raise SchedulerError(
            SchedulerErrorCode.SEQ_CONFLICT, turn_id=turn_id, seq=seq
        )
    return seq


def append_event(
    turn_id: str,
    event_type: TurnEvent | str,
    payload: Mapping[str, object],
    *,
    event_id: str | None = None,
    conn_factory: Callable[[], sqlite3.Connection] = get_connection,
) -> int:
    """独立事务版：请求路径写提示 / 驳回留痕用。"""
    conn = conn_factory()
    try:
        conn.execute("BEGIN IMMEDIATE")
        try:
            seq = append_event_in_txn(
                conn, turn_id, event_type, payload, event_id=event_id
            )
            conn.execute("COMMIT")
        except BaseException:
            if conn.in_transaction:
                conn.execute("ROLLBACK")
            raise
    finally:
        conn.close()
    return seq


__all__ = ["append_event", "append_event_in_txn"]
