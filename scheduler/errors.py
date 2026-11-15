from __future__ import annotations

from dataclasses import dataclass

from models import TurnStatus
from scheduler.enums import SchedulerErrorCode


ERROR_MESSAGES: dict[SchedulerErrorCode, str] = {
    SchedulerErrorCode.INVALID_TRANSITION: "invalid transition",
    SchedulerErrorCode.GUARD_FAILED: "transition guard failed",
    SchedulerErrorCode.PLAN_NOT_VALIDATED: "plan not validated",
    SchedulerErrorCode.GATE_NOT_RESOLVED: "gate not resolved",
    SchedulerErrorCode.TERMINAL_STATE: "turn already in terminal state",
    SchedulerErrorCode.SEQ_CONFLICT: "sequence conflict",
    SchedulerErrorCode.STORAGE_UNAVAILABLE: "storage unavailable",
    SchedulerErrorCode.STATE_INCONSISTENT: "state inconsistent",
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