"""回合回放报告层：读事件流 → 全量推演 → 派生目标前缀结论 → 切片时间轴窗口。

依赖方向固定为 ``replay.py -> resume.py``：本模块只做"报告编排"，
推演本身仍由 ``scheduler.resume.replay_events`` 承担，未经改写。
"""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass

from models import TurnStatus
from scheduler.enums import (
    DivergenceReason,
    NON_TRANSITION_EVENTS,
    SchedulerErrorCode,
)
from scheduler.errors import ERROR_MESSAGES, ReplayResult, SchedulerError
from scheduler.resume import StoredEvent, replay_events

MAX_TIMELINE_LIMIT = 500
DEFAULT_TIMELINE_LIMIT = 100

_NON_TRANSITION_VALUES = frozenset(event.value for event in NON_TRANSITION_EVENTS)


@dataclass(frozen=True, slots=True)
class ReplayWindow:
    """时间轴窗口：从 ``after_seq`` 之后向后取 ``limit`` 条。"""

    after_seq: int = 0
    limit: int = DEFAULT_TIMELINE_LIMIT


@dataclass(frozen=True, slots=True)
class ReplayStep:
    """单条事件的推演轨迹：只描述"发生了什么"，不含业务文案。"""

    seq: int
    from_state: TurnStatus | None
    to_state: TurnStatus | None
    is_transition: bool
    applied: bool


@dataclass(frozen=True, slots=True)
class TurnReplayEntry:
    """时间轴单条目：一条事件在推演前缀中的定位与状态着色。"""

    event_id: str
    seq: int
    type: str
    payload: Mapping[str, object]
    created_at: str
    from_state: str | None
    to_state: str | None
    is_transition: bool
    is_divergence: bool


@dataclass(frozen=True, slots=True)
class ReplayReport:
    """回放结论：目标前缀的推演结果 + 一页时间轴条目。"""

    turn_id: str
    target_seq: int
    max_seq: int
    state: TurnStatus | None
    next_seq: int
    event_count: int
    consistent: bool
    first_divergence: int | None
    divergence_reason: DivergenceReason | None
    matches_current: bool | None
    entries: tuple[TurnReplayEntry, ...]
    has_more: bool


def _state_text(state: TurnStatus | None) -> str | None:
    return None if state is None else str(state)


def _payload_dict(raw: object) -> Mapping[str, object]:
    if isinstance(raw, Mapping):
        return dict(raw)
    if isinstance(raw, str):
        try:
            value = json.loads(raw)
        except ValueError:
            return {}
        if isinstance(value, dict):
            return value
    return {}


def _is_transition_type(raw: object) -> bool:
    # 判定不依赖推演是否成功：前端可按类型稳定分组，不会因某个点位失败而"变成非迁移事件"。
    return str(raw) not in _NON_TRANSITION_VALUES


def _load_events(
    turn_id: str, conn_factory: Callable[[], sqlite3.Connection]
) -> list[dict[str, object]]:
    try:
        conn = conn_factory()
    except sqlite3.Error as exc:
        raise SchedulerError(
            SchedulerErrorCode.STORAGE_UNAVAILABLE, turn_id=turn_id
        ) from exc
    try:
        rows = conn.execute(
            "SELECT event_id, seq, type, payload, created_at FROM events "
            "WHERE turn_id = ? ORDER BY seq ASC",
            (turn_id,),
        ).fetchall()
    except sqlite3.Error as exc:
        raise SchedulerError(
            SchedulerErrorCode.STORAGE_UNAVAILABLE, turn_id=turn_id
        ) from exc
    finally:
        conn.close()
    return [dict(row) for row in rows]


def build_timeline_entries(
    steps: Sequence[ReplayStep],
    events: Sequence[Mapping[str, object]],
    window: ReplayWindow,
    *,
    divergence_seq: int | None,
    divergence_reason: DivergenceReason | None,
    max_seq: int,
) -> tuple[tuple[TurnReplayEntry, ...], bool]:
    """按三段式规则组装时间轴条目（纯函数，无 IO）。"""
    # 原因文案由报告层承载（ReplayReport.divergence_reason），条目本身只标记首个分歧点。
    _ = divergence_reason
    if max_seq <= 0:
        return (), False

    by_seq = {step.seq: step for step in steps}
    limit = min(max(int(window.limit), 1), MAX_TIMELINE_LIMIT)
    start = max(1, int(window.after_seq) + 1)
    ordered = sorted(events, key=lambda row: int(row["seq"]))
    candidates = [row for row in ordered if int(row["seq"]) >= start]
    page = candidates[: limit + 1]
    has_more = len(page) > limit

    entries: list[TurnReplayEntry] = []
    for row in page[:limit]:
        seq = int(row["seq"])
        step = by_seq.get(seq)
        is_divergence = divergence_seq is not None and seq == divergence_seq
        if is_divergence:
            # 分歧点本身：前值照填、后值未知。
            from_state = _state_text(step.from_state) if step is not None else None
            to_state = None
        elif step is not None:
            from_state = _state_text(step.from_state)
            to_state = _state_text(step.to_state)
        else:
            # 未推演到（分歧点之后 / 目标序号之后）：事件存在但状态不可知。
            from_state = None
            to_state = None
        entries.append(
            TurnReplayEntry(
                event_id=str(row["event_id"]),
                seq=seq,
                type=str(row["type"]),
                payload=_payload_dict(row["payload"]),
                created_at=str(row["created_at"]),
                from_state=from_state,
                to_state=to_state,
                is_transition=_is_transition_type(row["type"]),
                is_divergence=is_divergence,
            )
        )
    return tuple(entries), has_more


def replay_turn_at(
    turn_id: str,
    *,
    current_status: TurnStatus | None,
    current_seq: int,
    target_seq: int | None = None,
    window: ReplayWindow = ReplayWindow(),
    conn_factory: Callable[[], sqlite3.Connection],
) -> ReplayReport:
    """在 ``target_seq`` 处推演该回合，并给出与当前回合记录的一致性结论。"""
    rows = _load_events(turn_id, conn_factory)
    events = [
        StoredEvent(
            seq=int(row["seq"]),
            type=row["type"],
            payload=row["payload"],  # type: ignore[arg-type]
        )
        for row in rows
    ]
    max_seq = int(rows[-1]["seq"]) if rows else 0
    explicit = target_seq is not None
    target = int(target_seq) if explicit else max_seq
    if explicit and target < 1:
        raise SchedulerError(
            SchedulerErrorCode.REPLAY_TARGET_INVALID, turn_id=turn_id, seq=target
        )
    if target > max_seq:
        raise SchedulerError(
            SchedulerErrorCode.REPLAY_TARGET_UNREACHABLE,
            turn_id=turn_id,
            seq=target,
            message=ERROR_MESSAGES[
                SchedulerErrorCode.REPLAY_TARGET_UNREACHABLE
            ].format(target_seq=target, max_seq=max_seq),
        )
    if max_seq == 0:
        # 空回合：没有可推演的前缀，也没有任何条目。
        return ReplayReport(
            turn_id=turn_id,
            target_seq=0,
            max_seq=0,
            state=None,
            next_seq=1,
            event_count=0,
            consistent=False,
            first_divergence=1,
            divergence_reason=DivergenceReason.EVENT_EMPTY,
            matches_current=None,
            entries=(),
            has_more=False,
        )

    steps: list[ReplayStep] = []
    result: ReplayResult = replay_events(events, observe=steps.append)

    prefix = [step for step in steps if step.seq <= target]
    divergence = next(
        (step.seq for step in prefix if step.is_transition and not step.applied),
        None,
    )
    applied = [step for step in prefix if step.applied]
    state = applied[-1].to_state if applied else None
    next_seq = target + 1
    consistent = divergence is None
    reason = result.divergence_reason if divergence is not None else None

    matches_current: bool | None = None
    if target == max_seq:
        matches_current = state == current_status and next_seq - 1 == current_seq
        if not matches_current and consistent:
            # 首个分歧不被后续覆盖：只有此前完全一致时，末态不吻合才是"首个"分歧。
            consistent = False
            divergence = current_seq
            reason = DivergenceReason.FINAL_STATE_MISMATCH

    entries, has_more = build_timeline_entries(
        prefix,
        rows,
        window,
        divergence_seq=divergence,
        divergence_reason=reason,
        max_seq=max_seq,
    )
    return ReplayReport(
        turn_id=turn_id,
        target_seq=target,
        max_seq=max_seq,
        state=state,
        next_seq=next_seq,
        event_count=len(events),
        consistent=consistent,
        first_divergence=divergence,
        divergence_reason=reason,
        matches_current=matches_current,
        entries=entries,
        has_more=has_more,
    )
