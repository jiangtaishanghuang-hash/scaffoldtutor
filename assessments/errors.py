from __future__ import annotations

from assessments.enums import AssessmentErrorCode

_STATUS_BY_CODE: dict[AssessmentErrorCode, int] = {
    AssessmentErrorCode.TURN_NOT_FOUND: 404,
    AssessmentErrorCode.TURN_NOT_READY: 409,
    AssessmentErrorCode.UNKNOWN_QUESTION: 422,
    AssessmentErrorCode.STORAGE_UNAVAILABLE: 503,
}


class AssessmentError(Exception):
    """领域错误：带上 HTTP 语义，路由层只做翻译不做判断。"""

    def __init__(
        self,
        code: AssessmentErrorCode,
        message: str,
        *,
        status_code: int | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code or _STATUS_BY_CODE.get(code, 400)
