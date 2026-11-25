from __future__ import annotations

from evaluations.enums import EvaluationErrorCode

_STATUS: dict[EvaluationErrorCode, int] = {
    EvaluationErrorCode.TURN_ABSENT: 404,
    EvaluationErrorCode.EVALUATION_NOT_FOUND: 404,
    EvaluationErrorCode.EVALUATION_NOT_VISIBLE: 404,
    EvaluationErrorCode.EVALUATION_NOT_DRAFT: 409,
    EvaluationErrorCode.EMPTY_EVIDENCE: 422,
    EvaluationErrorCode.EVIDENCE_INVALID: 422,
    EvaluationErrorCode.BREAKER_OPEN: 503,
}


class EvaluationError(Exception):
    def __init__(
        self,
        code: EvaluationErrorCode,
        message: str,
        *,
        status_code: int | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code or _STATUS[code]
