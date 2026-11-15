"""ContextManager 的稳定错误码与受控异常。"""

from __future__ import annotations

from enum import StrEnum


class ContextErrorCode(StrEnum):
    CONTEXT_ITEM_INVALID = "CONTEXT_ITEM_INVALID"
    CONTEXT_ITEM_DUPLICATE = "CONTEXT_ITEM_DUPLICATE"
    CONTEXT_BUDGET_EXCEEDED = "CONTEXT_BUDGET_EXCEEDED"
    CONTEXT_INPUT_INVALID = "CONTEXT_INPUT_INVALID"


class ContextError(Exception):
    """受控失败：调用方只需处理这一种异常类型。

    detail 只允许写定位信息，不得携带条目全文。
    """

    def __init__(
        self,
        code: ContextErrorCode,
        *,
        item_id: str | None = None,
        detail: str = "",
    ) -> None:
        self.code = code
        self.item_id = item_id
        self.detail = detail
        message = str(code)
        if item_id:
            message = f"{message}: {item_id}"
        if detail:
            message = f"{message} ({detail})"
        super().__init__(message)


__all__ = ["ContextError", "ContextErrorCode"]