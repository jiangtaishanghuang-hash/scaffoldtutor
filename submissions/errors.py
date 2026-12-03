from __future__ import annotations

from submissions.enums import SubmissionErrorCode

_STATUS_BY_CODE: dict[SubmissionErrorCode, int] = {
    SubmissionErrorCode.TURN_NOT_FOUND: 404,
    SubmissionErrorCode.TURN_NOT_READY: 409,
    SubmissionErrorCode.STORAGE_UNAVAILABLE: 503,
}


class SubmissionError(Exception):
    """领域错误：带上 HTTP 语义，路由层只做翻译不做判断。"""

    def __init__(
        self,
        code: SubmissionErrorCode,
        message: str,
        *,
        status_code: int | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code or _STATUS_BY_CODE.get(code, 400)
