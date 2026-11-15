from __future__ import annotations

from enum import StrEnum


class PlanVersionErrorCode(StrEnum):
    PLAN_VERSION_NOT_FOUND = "PLAN_VERSION_NOT_FOUND"
    PLAN_VERSION_CONFLICT = "PLAN_VERSION_CONFLICT"
    PLAN_REASON_REQUIRED = "PLAN_REASON_REQUIRED"
    PLAN_CHANGE_INVALID = "PLAN_CHANGE_INVALID"
    PLAN_TURN_TERMINAL = "PLAN_TURN_TERMINAL"
    PLAN_ROLLBACK_TARGET_INVALID = "PLAN_ROLLBACK_TARGET_INVALID"
    PLAN_APPLY_NOT_PENDING = "PLAN_APPLY_NOT_PENDING"


_HTTP_BY_CODE: dict[PlanVersionErrorCode, int] = {
    PlanVersionErrorCode.PLAN_VERSION_NOT_FOUND: 404,
    PlanVersionErrorCode.PLAN_VERSION_CONFLICT: 409,
    PlanVersionErrorCode.PLAN_REASON_REQUIRED: 422,
    PlanVersionErrorCode.PLAN_CHANGE_INVALID: 422,
    PlanVersionErrorCode.PLAN_TURN_TERMINAL: 409,
    PlanVersionErrorCode.PLAN_ROLLBACK_TARGET_INVALID: 422,
    PlanVersionErrorCode.PLAN_APPLY_NOT_PENDING: 409,
}

_MESSAGE_BY_CODE: dict[PlanVersionErrorCode, str] = {
    PlanVersionErrorCode.PLAN_VERSION_NOT_FOUND: "plan version not found",
    PlanVersionErrorCode.PLAN_VERSION_CONFLICT: "plan version conflict",
    PlanVersionErrorCode.PLAN_REASON_REQUIRED: "reason is required",
    PlanVersionErrorCode.PLAN_CHANGE_INVALID: "plan change is invalid",
    PlanVersionErrorCode.PLAN_TURN_TERMINAL: "turn is terminal",
    PlanVersionErrorCode.PLAN_ROLLBACK_TARGET_INVALID: "rollback target is invalid",
    PlanVersionErrorCode.PLAN_APPLY_NOT_PENDING: "plan version is not pending",
}


class PlanVersionError(Exception):
    def __init__(
        self,
        code: PlanVersionErrorCode,
        *,
        current_plan_version: int | None = None,
    ) -> None:
        super().__init__(_MESSAGE_BY_CODE[code])
        self.code = code
        self.message = _MESSAGE_BY_CODE[code]
        self.current_plan_version = current_plan_version

    @property
    def http_status(self) -> int:
        return _HTTP_BY_CODE[self.code]

class TurnAbsentError(LookupError):
    def __init__(self, turn_id: str) -> None:
        super().__init__("turn not found")
        self.turn_id = turn_id