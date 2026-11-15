"""T9 轻量化自有错误码。

与 T7 的 `agents.contracts.ErrorCode` 严格隔离：本包的失败一律用这里的码，
T7 的失败原样向上传递，不做二次包装。
"""

from __future__ import annotations

from enum import StrEnum


class LightweightErrorCode(StrEnum):
    ROUTE_STAGE_INVALID = "ROUTE_STAGE_INVALID"
    ROUTE_CONFIG_INVALID = "ROUTE_CONFIG_INVALID"
    CACHE_KEY_INVALID = "CACHE_KEY_INVALID"
    CACHE_ENTRY_INVALID = "CACHE_ENTRY_INVALID"
    STRUCTURED_OUTPUT_UNSUPPORTED = "STRUCTURED_OUTPUT_UNSUPPORTED"
    STREAM_TIMEOUT = "STREAM_TIMEOUT"
    CACHE_CONFIG_INVALID = "CACHE_CONFIG_INVALID"


_MESSAGES: dict[LightweightErrorCode, str] = {
    LightweightErrorCode.ROUTE_STAGE_INVALID: "stage 非法或未在受控集合内",
    LightweightErrorCode.ROUTE_CONFIG_INVALID: "路由配置非法",
    LightweightErrorCode.CACHE_KEY_INVALID: "缓存键非法（缺少隔离维度）",
    LightweightErrorCode.CACHE_ENTRY_INVALID: "缓存条目失效",
    LightweightErrorCode.STRUCTURED_OUTPUT_UNSUPPORTED: "模型端点不支持声明式结构化输出",
    LightweightErrorCode.STREAM_TIMEOUT: "流式输出超时",
    LightweightErrorCode.CACHE_CONFIG_INVALID: "缓存配置非法（负缓存白名单或容量冲突）",
}


class LightweightError(Exception):
    def __init__(
        self,
        code: LightweightErrorCode,
        *,
        detail: str | None = None,
    ) -> None:
        self.code = code
        self.message = _MESSAGES[code]
        self.detail = detail
        super().__init__(f"{code.value}: {detail}" if detail else code.value)


__all__ = ["LightweightError", "LightweightErrorCode"]
