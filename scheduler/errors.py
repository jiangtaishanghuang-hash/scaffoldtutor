from __future__ import annotations

from dataclasses import dataclass

from models import TurnStatus
from scheduler.enums import DivergenceReason, SchedulerErrorCode


ERROR_MESSAGES: dict[SchedulerErrorCode, str] = {
    SchedulerErrorCode.INVALID_TRANSITION: "invalid transition",
    SchedulerErrorCode.GUARD_FAILED: "transition guard failed",
    SchedulerErrorCode.PLAN_NOT_VALIDATED: "plan not validated",
    SchedulerErrorCode.GATE_NOT_RESOLVED: "gate not resolved",
    SchedulerErrorCode.TERMINAL_STATE: "turn already in terminal state",
    SchedulerErrorCode.SEQ_CONFLICT: "sequence conflict",
    SchedulerErrorCode.STORAGE_UNAVAILABLE: "storage unavailable",
    SchedulerErrorCode.STATE_INCONSISTENT: "state inconsistent",
    SchedulerErrorCode.REPLAY_TARGET_INVALID: "目标序号无效",
    SchedulerErrorCode.REPLAY_TARGET_UNREACHABLE: (
        "目标序号 {target_seq} 超出该回合最大事件序号 {max_seq}"
    ),
}


REASON_MESSAGES: dict[DivergenceReason, str] = {
    DivergenceReason.EVENT_EMPTY: "事件为空",
    DivergenceReason.SEQ_GAP: "事件序号出现断号",
    DivergenceReason.PAYLOAD_INVALID: "事件载荷非法",
    DivergenceReason.GUARD_UNSATISFIED: "迁移前提不成立",
    DivergenceReason.FINAL_STATE_MISMATCH: "推演末态与当前回合不一致",
}


class SchedulerError(Exception):
    def __init__(
        self,
        code: SchedulerErrorCode,
        *,
        turn_id: str | None = None,
        seq: int | None = None,
        message: str | None = None,
    ) -> None:
        self.code = code
        self.turn_id = turn_id
        self.seq = seq
        self.message = message or ERROR_MESSAGES[code]
        super().__init__(self.message)


@dataclass(frozen=True, slots=True)
class ApplyResult:
    turn_id: str
    state: TurnStatus
    seq: int
    applied: bool
    event_id: str


@dataclass(frozen=True, slots=True)
class ResumeResult:
    turn_id: str
    state: TurnStatus | None
    seq: int
    event_count: int
    consistent: bool
    first_divergence: int | None


@dataclass(frozen=True, slots=True)
class ReplayResult:
    state: TurnStatus | None
    next_seq: int
    ok: bool
    first_divergence: int | None
    divergence_reason: DivergenceReason | None = None