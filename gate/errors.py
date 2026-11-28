from __future__ import annotations

from gate.enums import HintErrorCode

_STATUS: dict[HintErrorCode, int] = {
    HintErrorCode.TURN_NOT_FOUND: 404,
    HintErrorCode.GATE_NOT_FOUND: 404,
    HintErrorCode.TURN_NOT_RUNNING: 409,
    HintErrorCode.HINT_GATE_PENDING: 409,
    HintErrorCode.HINTS_EXHAUSTED: 409,
    HintErrorCode.GATE_ALREADY_SUBMITTED: 409,
    HintErrorCode.REFLECTION_TOO_SHORT: 422,
    HintErrorCode.REFLECTION_TOO_LONG: 422,
    HintErrorCode.STORAGE_UNAVAILABLE: 503,
}


class HintError(Exception):
    def __init__(
        self,
        code: HintErrorCode,
        message: str,
        *,
        status_code: int | None = None,
        gate_id: str | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code or _STATUS[code]
        self.gate_id = gate_id
