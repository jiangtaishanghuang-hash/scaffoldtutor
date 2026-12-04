from __future__ import annotations

import json
import logging
import sqlite3
import uuid
from collections.abc import Callable, Mapping
from datetime import datetime, timezone

from infra.db import get_connection
from models import TurnStatus
from plan_version.enums import ApplyReason
from plan_version.hooks import after_event
from scheduler.enums import (
    GuardMode,
    SchedulerErrorCode,
    StepStatus,
    StepsEffect,
    TurnEvent,
)
from scheduler.errors import ApplyResult, SchedulerError
from scheduler.guards import GUARDS, TransitionContext
from scheduler.payloads import (
    EventPayload,
    GateResolvedPayload,
    StepCompletedPayload,
    StepStartedPayload,
    parse,
)
from scheduler.transitions import (
    Transition,
    lookup,
    normalize_event_type,
    rejection_code,
)


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


logger = logging.getLogger("scheduler.engine")


def _dump(payload: EventPayload) -> str:
    return json.dumps(payload.model_dump(), ensure_ascii=False)


class _GateLookup:
    def __init__(self, conn: sqlite3.Connection, turn_id: str) -> None:
        self._conn = conn
        self._turn_id = turn_id

    def submitted(self, gate_id: str) -> bool:
        row = self._conn.execute(
            "SELECT 1 FROM gates WHERE gate_id = ? AND turn_id = ? "
            "AND submitted_at IS NOT NULL",
            (gate_id, self._turn_id),
        ).fetchone()
        return row is not None

    def unsubmitted_exists(self) -> bool:
        row = self._conn.execute(
            "SELECT 1 FROM gates WHERE turn_id = ? AND submitted_at IS NULL LIMIT 1",
            (self._turn_id,),
        ).fetchone()
        return row is not None

    def belongs_to_turn(self, gate_id: str) -> bool:
        row = self._conn.execute(
            "SELECT 1 FROM gates WHERE gate_id = ? AND turn_id = ?",
            (gate_id, self._turn_id),
        ).fetchone()
        return row is not None

    def any_exists(self) -> bool:
        row = self._conn.execute(
            "SELECT 1 FROM gates WHERE turn_id = ? LIMIT 1", (self._turn_id,)
        ).fetchone()
        return row is not None


class _StepLookup:
    def __init__(self, conn: sqlite3.Connection, turn_id: str) -> None:
        self._conn = conn
        self._turn_id = turn_id

    def exists(self, order_no: int) -> bool:
        row = self._conn.execute(
            "SELECT 1 FROM steps WHERE turn_id = ? AND order_no = ?",
            (self._turn_id, order_no),
        ).fetchone()
        return row is not None

    def next_order_no(self, order_no: int) -> int | None:
        row = self._conn.execute(
            "SELECT MIN(order_no) AS n FROM steps WHERE turn_id = ? AND order_no > ?",
            (self._turn_id, order_no),
        ).fetchone()
        return None if row is None or row["n"] is None else int(row["n"])

    def status(self, order_no: int) -> StepStatus | None:
        row = self._conn.execute(
            "SELECT status FROM steps WHERE turn_id = ? AND order_no = ?",
            (self._turn_id, order_no),
        ).fetchone()
        if row is None:
            return None
        try:
            return StepStatus(row["status"])
        except ValueError:
            return None


def _fail_code(failures: list[SchedulerErrorCode]) -> SchedulerErrorCode:
    for code in failures:
        if code is not SchedulerErrorCode.GUARD_FAILED:
            return code
    return SchedulerErrorCode.GUARD_FAILED


def _select_transition(
    conn: sqlite3.Connection,
    turn_id: str,
    state: TurnStatus,
    seq: int,
    event: TurnEvent,
    payload: EventPayload,
) -> Transition:
    candidates = lookup(state, event)
    if not candidates:
        raise SchedulerError(rejection_code(state, event), turn_id=turn_id, seq=seq)
    ctx = TransitionContext(
        turn_id=turn_id,
        from_state=state,
        turn_seq=seq,
        payload=payload,
        gate_lookup=_GateLookup(conn, turn_id),
        step_lookup=_StepLookup(conn, turn_id),
        mode=GuardMode.ONLINE,
        turn_exists=True,
    )
    failures: list[SchedulerErrorCode] = []
    for candidate in candidates:
        result = GUARDS[candidate.guard](ctx)
        if result.ok:
            return candidate
        failures.append(result.code or SchedulerErrorCode.GUARD_FAILED)
    raise SchedulerError(_fail_code(failures), turn_id=turn_id, seq=seq)


def _step_order_no(payload: EventPayload) -> int:
    if isinstance(payload, (StepStartedPayload, StepCompletedPayload)):
        return payload.order_no
    if isinstance(payload, GateResolvedPayload) and payload.next_order_no is not None:
        return payload.next_order_no
    raise SchedulerError(SchedulerErrorCode.GUARD_FAILED)


def _update_step(
    conn: sqlite3.Connection,
    turn_id: str,
    order_no: int,
    status: StepStatus,
) -> None:
    cursor = conn.execute(
        "UPDATE steps SET status = ? WHERE turn_id = ? AND order_no = ?",
        (str(status), turn_id, order_no),
    )
    if cursor.rowcount != 1:
        raise SchedulerError(SchedulerErrorCode.GUARD_FAILED, turn_id=turn_id)


def _apply_effect_none(
    conn: sqlite3.Connection, turn_id: str, payload: EventPayload
) -> None:
    return None


def _apply_effect_start(
    conn: sqlite3.Connection, turn_id: str, payload: EventPayload
) -> None:
    _update_step(conn, turn_id, _step_order_no(payload), StepStatus.RUNNING)


def _apply_effect_complete(
    conn: sqlite3.Connection, turn_id: str, payload: EventPayload
) -> None:
    _update_step(conn, turn_id, _step_order_no(payload), StepStatus.DONE)


def _apply_effect_complete_and_start(
    conn: sqlite3.Connection, turn_id: str, payload: EventPayload
) -> None:
    if not isinstance(payload, StepCompletedPayload):
        raise SchedulerError(SchedulerErrorCode.GUARD_FAILED, turn_id=turn_id)
    _update_step(conn, turn_id, payload.order_no, StepStatus.DONE)
    if payload.next_order_no is None:
        raise SchedulerError(SchedulerErrorCode.GUARD_FAILED, turn_id=turn_id)
    _update_step(conn, turn_id, payload.next_order_no, StepStatus.RUNNING)


def _apply_effect_plan_approval(
    conn: sqlite3.Connection, turn_id: str, payload: EventPayload
) -> None:
    """计划级门禁放行：应用待生效版本（若有）并材料化执行图。

    学生驳回会留下 metadata-only 的 PENDING 版本（只记理由，没有节点），
    这类版本不能应用；此时回退到当前生效版本再材料化。
    """
    if not isinstance(payload, GateResolvedPayload) or payload.gate_kind != "PLAN_APPROVAL":
        raise SchedulerError(SchedulerErrorCode.GUARD_FAILED, turn_id=turn_id)
    from plan_version import store as pv_store
    from plan_version.enums import ContentState, MaterializeReason, PlanVersionStatus
    from plan_version.materialize import materialize_plan

    gate = conn.execute(
        "SELECT gate_id, submitted_at FROM gates WHERE turn_id = ? "
        "AND gate_kind = 'PLAN_APPROVAL' ORDER BY rowid DESC LIMIT 1",
        (turn_id,),
    ).fetchone()
    if gate is None or gate["submitted_at"] is not None:
        raise SchedulerError(SchedulerErrorCode.GATE_NOT_RESOLVED, turn_id=turn_id)

    pending = pv_store.get_pending(conn, turn_id)
    content: str
    version: int
    if pending is not None and pending.content_state is ContentState.COMPLETE:
        if pv_store.apply_pending(conn, turn_id, pending.version, _utc_now()) != 1:
            raise SchedulerError(
                SchedulerErrorCode.STATE_INCONSISTENT, turn_id=turn_id
            )
        if pv_store.set_turn_pointer(conn, turn_id, pending.version) != 1:
            raise SchedulerError(
                SchedulerErrorCode.STATE_INCONSISTENT, turn_id=turn_id
            )
        content = pending.plan_content
        version = pending.version
    else:
        row = conn.execute(
            "SELECT plan_version FROM turns WHERE turn_id = ?", (turn_id,)
        ).fetchone()
        pointer = None if row is None else row["plan_version"]
        active = (
            None
            if pointer is None
            else pv_store.get_version(conn, turn_id, int(pointer))
        )
        if active is None or active.status is not PlanVersionStatus.APPLIED:
            raise SchedulerError(
                SchedulerErrorCode.STATE_INCONSISTENT, turn_id=turn_id
            )
        content = active.plan_content
        version = active.version
        # 驳回留下的是 metadata-only 版本（只有理由、没有节点），不能让它
        # 在放行后被 after_event 钩子误应用；直接作废，指针留在生效版本。
        if pending is not None:
            pv_store.mark_superseded(conn, turn_id, version)

    materialized = materialize_plan(
        conn, turn_id=turn_id, version=version, plan_content=content
    )
    if materialized.reason is MaterializeReason.INVALID_PLAN:
        raise SchedulerError(SchedulerErrorCode.STATE_INCONSISTENT, turn_id=turn_id)
    cursor = conn.execute(
        "UPDATE gates SET state = 'APPROVED', submitted_at = ? "
        "WHERE gate_id = ? AND submitted_at IS NULL",
        (_utc_now(), str(gate["gate_id"])),
    )
    if cursor.rowcount != 1:
        raise SchedulerError(SchedulerErrorCode.STATE_INCONSISTENT, turn_id=turn_id)


_STEPS_EFFECTS: dict[
    StepsEffect, Callable[[sqlite3.Connection, str, EventPayload], None]
] = {
    StepsEffect.NONE: _apply_effect_none,
    StepsEffect.START_STEP: _apply_effect_start,
    StepsEffect.COMPLETE_CURRENT: _apply_effect_complete,
    StepsEffect.COMPLETE_AND_START_NEXT: _apply_effect_complete_and_start,
    StepsEffect.PLAN_APPROVAL: _apply_effect_plan_approval,
}


def _rollback_quietly(conn: sqlite3.Connection) -> None:
    if conn.in_transaction:
        try:
            conn.execute("ROLLBACK")
        except sqlite3.Error:
            pass


def _close_quietly(conn: sqlite3.Connection) -> None:
    try:
        conn.close()
    except sqlite3.Error:
        pass


def _map_sqlite_error(exc: sqlite3.Error) -> SchedulerError:
    """把 SQLite 完整性错误映射到具体的调度错误码。

    只按约束名判定：``events(turn_id, seq)`` 的唯一冲突才是序号冲突，
    ``steps(turn_id, order_no)`` 冲突与其它完整性错误属于状态不一致——
    以前一律判 SEQ_CONFLICT，会把"步骤重复"误报成"序号冲突"。
    """
    if isinstance(exc, sqlite3.IntegrityError):
        message = str(exc).lower()
        if "foreign key" in message:
            return SchedulerError(SchedulerErrorCode.GUARD_FAILED)
        if "events.turn_id, events.seq" in message:
            return SchedulerError(SchedulerErrorCode.SEQ_CONFLICT)
        return SchedulerError(SchedulerErrorCode.STATE_INCONSISTENT)
    return SchedulerError(SchedulerErrorCode.STORAGE_UNAVAILABLE)


def create_turn(
    student_id: str,
    topic: str,
    *,
    require_plan_approval: bool = False,
    turn_id: str | None = None,
    event_id: str | None = None,
    client_request_id: str | None = None,
    conn_factory: Callable[[], sqlite3.Connection] = get_connection,
) -> ApplyResult:
    if not student_id.strip() or not topic.strip():
        raise SchedulerError(SchedulerErrorCode.GUARD_FAILED)
    turn_id = turn_id or str(uuid.uuid4())
    event_id = event_id or str(uuid.uuid4())
    payload = parse(
        TurnEvent.TURN_CREATED,
        {
            "student_id": student_id,
            "topic": topic,
            "require_plan_approval": bool(require_plan_approval),
        },
    )
    transition = lookup(None, TurnEvent.TURN_CREATED)[0]
    now = _utc_now()
    try:
        conn = conn_factory()
    except sqlite3.Error as exc:
        raise _map_sqlite_error(exc) from exc
    try:
        conn.execute("BEGIN IMMEDIATE")
        conn.execute(
            "INSERT INTO turns "
            "(turn_id, student_id, topic, status, seq, created_at, updated_at, "
            "client_request_id, require_plan_approval) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                turn_id,
                student_id,
                topic,
                str(transition.to_state),
                1,
                now,
                now,
                client_request_id,
                1 if require_plan_approval else 0,
            ),
        )
        conn.execute(
            "INSERT INTO events "
            "(event_id, turn_id, type, payload, seq, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (
                event_id,
                turn_id,
                str(TurnEvent.TURN_CREATED),
                _dump(payload),
                1,
                now,
            ),
        )
        conn.execute("COMMIT")
    except sqlite3.IntegrityError as exc:
        _rollback_quietly(conn)
        if (
            client_request_id is None
            or "turns.student_id, turns.client_request_id" not in str(exc)
        ):
            raise _map_sqlite_error(exc) from exc
        existing = conn.execute(
            "SELECT turn_id, status, seq FROM turns "
            "WHERE student_id = ? AND client_request_id = ?",
            (student_id, client_request_id),
        ).fetchone()
        if existing is None:
            raise _map_sqlite_error(exc) from exc
        return ApplyResult(
            turn_id=existing["turn_id"],
            state=TurnStatus(existing["status"]),
            seq=int(existing["seq"]),
            applied=False,
            event_id=str(uuid.uuid4()),
        )
    except sqlite3.Error as exc:
        _rollback_quietly(conn)
        raise _map_sqlite_error(exc) from exc
    except Exception:
        _rollback_quietly(conn)
        raise
    finally:
        _rollback_quietly(conn)
        _close_quietly(conn)
    return ApplyResult(
        turn_id=turn_id,
        state=transition.to_state,
        seq=1,
        applied=True,
        event_id=event_id,
    )


def apply_event(
    turn_id: str,
    event_type: TurnEvent | str,
    payload: Mapping[str, object],
    *,
    expected_seq: int,
    event_id: str | None = None,
    conn_factory: Callable[[], sqlite3.Connection] = get_connection,
) -> ApplyResult:
    event = normalize_event_type(event_type)
    parsed = parse(event, payload)
    if not isinstance(expected_seq, int) or expected_seq < 1:
        raise SchedulerError(SchedulerErrorCode.SEQ_CONFLICT, turn_id=turn_id)
    generated_event_id = event_id or str(uuid.uuid4())
    now = _utc_now()
    try:
        conn = conn_factory()
    except sqlite3.Error as exc:
        raise _map_sqlite_error(exc) from exc
    try:
        conn.execute("BEGIN IMMEDIATE")
        row = conn.execute(
            "SELECT status, seq FROM turns WHERE turn_id = ?", (turn_id,)
        ).fetchone()
        if row is None:
            raise SchedulerError(
                SchedulerErrorCode.INVALID_TRANSITION,
                turn_id=turn_id,
                seq=expected_seq,
            )
        try:
            state = TurnStatus(str(row["status"]))
        except ValueError as exc:
            # 库里出现未登记的回合状态：属状态不一致，不能再当"未分类异常"抛出。
            raise SchedulerError(
                SchedulerErrorCode.STATE_INCONSISTENT,
                turn_id=turn_id,
                seq=expected_seq,
            ) from exc
        current_seq = int(row["seq"])
        if event_id is not None:
            existing = conn.execute(
                "SELECT turn_id, seq FROM events WHERE event_id = ?", (event_id,)
            ).fetchone()
            if existing is not None:
                if existing["turn_id"] != turn_id:
                    raise SchedulerError(
                        SchedulerErrorCode.SEQ_CONFLICT, turn_id=turn_id
                    )
                conn.execute("ROLLBACK")
                return ApplyResult(
                    turn_id=turn_id,
                    state=state,
                    seq=int(existing["seq"]),
                    applied=False,
                    event_id=generated_event_id,
                )
        if expected_seq != current_seq:
            raise SchedulerError(
                SchedulerErrorCode.SEQ_CONFLICT, turn_id=turn_id, seq=expected_seq
            )
        transition = _select_transition(
            conn, turn_id, state, current_seq, event, parsed
        )
        next_seq = current_seq + 1
        conn.execute(
            "INSERT INTO events "
            "(event_id, turn_id, type, payload, seq, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (
                generated_event_id,
                turn_id,
                str(event),
                _dump(parsed),
                next_seq,
                now,
            ),
        )
        cursor = conn.execute(
            "UPDATE turns SET status = ?, seq = ?, updated_at = ? "
            "WHERE turn_id = ? AND seq = ?",
            (str(transition.to_state), next_seq, now, turn_id, current_seq),
        )
        if cursor.rowcount != 1:
            raise SchedulerError(
                SchedulerErrorCode.SEQ_CONFLICT, turn_id=turn_id, seq=expected_seq
            )
        _STEPS_EFFECTS[transition.steps_effect](conn, turn_id, parsed)
        # 计划版本边界生效：失败时不能打断状态迁移（本卡不改业务），
        # 但"存储缺失导致静默跳过"必须留下告警，否则计划永远不生效且无人知晓。
        hook_outcome = after_event(conn, turn_id, str(event), parsed.model_dump())
        if (
            hook_outcome is not None
            and hook_outcome.reason is ApplyReason.STORAGE_SKIPPED
        ):
            logger.warning(
                "plan_version hook skipped: storage missing (turn=%s event=%s)",
                turn_id,
                str(event),
            )
        # 计划版本钩子可能追加非迁移事件（材料化写入 STEP_CREATED），
        # turns.seq 会继续前进；返回值必须是真实序号，否则客户端拿旧游标重拉。
        seq_row = conn.execute(
            "SELECT seq FROM turns WHERE turn_id = ?", (turn_id,)
        ).fetchone()
        if seq_row is not None:
            next_seq = int(seq_row["seq"])
        conn.execute("COMMIT")
    except SchedulerError:
        _rollback_quietly(conn)
        raise
    except sqlite3.Error as exc:
        _rollback_quietly(conn)
        raise _map_sqlite_error(exc) from exc
    except Exception:
        _rollback_quietly(conn)
        raise
    finally:
        _rollback_quietly(conn)
        _close_quietly(conn)
    return ApplyResult(
        turn_id=turn_id,
        state=transition.to_state,
        seq=next_seq,
        applied=True,
        event_id=generated_event_id,
    )