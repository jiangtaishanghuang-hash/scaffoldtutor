from __future__ import annotations

from pathplan.enums import PathErrorCode


_STATUS_BY_CODE: dict[PathErrorCode, int] = {
    PathErrorCode.TURN_NOT_FOUND: 404,
    PathErrorCode.ADJUSTMENT_NOT_FOUND: 404,
    PathErrorCode.ADJUSTMENT_NOT_PROPOSED: 409,
    PathErrorCode.EMPTY_PATH: 409,
    PathErrorCode.STORAGE_UNAVAILABLE: 503,
}


class PathError(Exception):
    def __init__(
        self,
        code: PathErrorCode,
        message: str,
        *,
        status_code: int | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code or _STATUS_BY_CODE[code]
