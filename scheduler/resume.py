from __future__ import annotations

import json
import sqlite3
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING

from infra.db import get_connection
from models import TurnStatus
from scheduler.enums import (
    DivergenceReason,
    GuardMode,
    NON_TRANSITION_EVENTS,
    SchedulerErrorCode,
)
from scheduler.errors import ReplayResult, ResumeResult, SchedulerError
from scheduler.guards import (
    GUARDS,
    EmptyGateLookup,
    EmptyStepLookup,
    TransitionContext,
)
from scheduler.payloads import parse
from scheduler.transitions import lookup, normalize_event_type

if TYPE_CHECKING:
    from scheduler.replay import ReplayStep


@dataclass(frozen=True, slots=True)
class StoredEvent:
    seq: int
    type: object
    payload: Mapping[str, object] | str


def _payload_mapping(raw: Mapping[str, object] | str) -> Mapping[str, object]:
    if isinstance(raw, str):
        return json.loads(raw)
    return raw


def _emit(
    observe: Callable[[ReplayStep], None] | None,
    seq: int,
    from_state: TurnStatus | None,
    to_state: TurnStatus | None,
    is_transition: bool,
    applied: bool,
) -> None:
    if observe is None:
        return
    # 运行期需要真实类对象；模块级导入会与 scheduler.replay 形成循环依赖，
    # 因此延迟到回调真正发生时再取（observe 为 None 时不付出任何代价）。
    from scheduler.replay import ReplayStep

    observe(
        ReplayStep(
            seq=seq,
            from_state=from_state,
            to_state=to_state,
            is_transition=is_transition,
            applied=applied,
        )
    )


def replay_events(
    events: Sequence[StoredEvent],
    *,
    observe: Callable[[ReplayStep], None] | None = None,
) -> ReplayResult:
    ordered = sorted(events, key=lambda event: int(event.seq))
    state: TurnStatus | None = None
    expected = 1
    for event in ordered:
        seq = int(event.seq)
        if seq != expected:
            _emit(observe, expected, state, None, True, False)
            return ReplayResult(
                state,
                expected,
                False,
                seq,
                divergence_reason=DivergenceReason.SEQ_GAP,
            )
        try:
            event_type = normalize_event_type(event.type)
            payload = parse(event_type, _payload_mapping(event.payload))
        except (SchedulerError, ValueError, TypeError):
            _emit(observe, seq, state, None, True, False)
            return ReplayResult(
                state,
                expected,
                False,
                seq,
                divergence_reason=DivergenceReason.PAYLOAD_INVALID,
            )
        # 非迁移事件只记录事实（材料化 / 提示 / 驳回留痕），不改变回合状态；
        # 跳过而不是落进 lookup() 的"无候选"分支，否则合法回合会被误判不一致。
        if event_type in NON_TRANSITION_EVENTS:
            _emit(observe, seq, state, None, False, False)
            expected += 1
            continue
        candidates = lookup(state, event_type)
        if not candidates:
            _emit(observe, seq, state, None, True, False)
            return ReplayResult(
                state,
                expected,
                False,
                seq,
                divergence_reason=DivergenceReason.GUARD_UNSATISFIED,
            )
        ctx = TransitionContext(
            turn_id="",
            from_state=state,
            turn_seq=seq - 1,
            payload=payload,
            gate_lookup=EmptyGateLookup(),
            step_lookup=EmptyStepLookup(),
            mode=GuardMode.REPLAY,
        )
        chosen = next(
            (item for item in candidates if GUARDS[item.guard](ctx).ok), None
        )
        if chosen is None:
            _emit(observe, seq, state, None, True, False)
            return ReplayResult(
                state,
                expected,
                False,
                seq,
                divergence_reason=DivergenceReason.GUARD_UNSATISFIED,
            )
        _emit(observe, seq, state, chosen.to_state, True, True)
        state = chosen.to_state
        expected += 1
    return ReplayResult(state, expected, True, None)


def _inspect(
    turn_id: str, conn_factory: Callable[[], sqlite3.Connection]
) -> ResumeResult:
    try:
        conn = conn_factory()
    except sqlite3.Error as exc:
        raise SchedulerError(
            SchedulerErrorCode.STORAGE_UNAVAILABLE, turn_id=turn_id
        ) from exc
    try:
        row = conn.execute(
            "SELECT status, seq FROM turns WHERE turn_id = ?", (turn_id,)
        ).fetchone()
        if row is None:
            raise SchedulerError(SchedulerErrorCode.INVALID_TRANSITION, turn_id=turn_id)
        try:
            row_state = TurnStatus(row["status"])
        except ValueError as exc:
            raise SchedulerError(
                SchedulerErrorCode.STATE_INCONSISTENT,
                turn_id=turn_id,
                seq=int(row["seq"]),
            ) from exc
        row_seq = int(row["seq"])
        events = [
            StoredEvent(seq=int(item["seq"]), type=item["type"], payload=item["payload"])
            for item in conn.execute(
                "SELECT seq, type, payload FROM events "
                "WHERE turn_id = ? ORDER BY seq ASC",
                (turn_id,),
            ).fetchall()
        ]
    except sqlite3.Error as exc:
        raise SchedulerError(
            SchedulerErrorCode.STORAGE_UNAVAILABLE, turn_id=turn_id
        ) from exc
    finally:
        conn.close()

    event_count = len(events)
    if event_count == 0:
        # 合法回合一定由 TURN_CREATED 开篇（建回合统一走状态机），
        # 因此"没有任何事件"本身就是不一致，不能再当作兼容态放过。
        return ResumeResult(
            turn_id=turn_id,
            state=row_state,
            seq=row_seq,
            event_count=0,
            consistent=False,
            first_divergence=1,
        )

    replay = replay_events(events)
    if not replay.ok:
        return ResumeResult(
            turn_id=turn_id,
            state=replay.state,
            seq=row_seq,
            event_count=event_count,
            consistent=False,
            first_divergence=replay.first_divergence,
        )
    if replay.state is not row_state:
        return ResumeResult(
            turn_id=turn_id,
            state=row_state,
            seq=row_seq,
            event_count=event_count,
            consistent=False,
            first_divergence=row_seq,
        )
    if replay.next_seq - 1 != row_seq:
        return ResumeResult(
            turn_id=turn_id,
            state=row_state,
            seq=row_seq,
            event_count=event_count,
            consistent=False,
            first_divergence=replay.next_seq,
        )
    return ResumeResult(
        turn_id=turn_id,
        state=row_state,
        seq=row_seq,
        event_count=event_count,
        consistent=True,
        first_divergence=None,
    )


def resume_turn(
    turn_id: str,
    *,
    conn_factory: Callable[[], sqlite3.Connection] = get_connection,
) -> ResumeResult:
    result = _inspect(turn_id, conn_factory)
    if not result.consistent:
        raise SchedulerError(
            SchedulerErrorCode.STATE_INCONSISTENT,
            turn_id=turn_id,
            seq=result.first_divergence,
        )
    return result


def verify_consistency(
    turn_id: str,
    *,
    conn_factory: Callable[[], sqlite3.Connection] = get_connection,
) -> ResumeResult:
    return _inspect(turn_id, conn_factory)