"""生成期的稳定契约：错误码、错误文案、失败摘要。

这一层不依赖 `plan.generator`，因此 `plan.messages` 可以只依赖这里，
避免「generator → messages → generator」的循环导入。
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum


class GenerationErrorCode(StrEnum):
    GENERATION_REQUEST_INVALID = "GENERATION_REQUEST_INVALID"
    PLAN_WHITELIST_MISSING = "PLAN_WHITELIST_MISSING"
    GENERATION_STATE_NOT_ALLOWED = "GENERATION_STATE_NOT_ALLOWED"
    MODEL_TIMEOUT = "MODEL_TIMEOUT"
    MODEL_UNAVAILABLE = "MODEL_UNAVAILABLE"
    PLAN_OUTPUT_UNSTRUCTURED = "PLAN_OUTPUT_UNSTRUCTURED"
    PLAN_CONTRACT_VIOLATED = "PLAN_CONTRACT_VIOLATED"
    PLAN_INVALID = "PLAN_INVALID"
    GENERATION_FAILED = "GENERATION_FAILED"
    PLAN_EVENT_REJECTED = "PLAN_EVENT_REJECTED"
    STORAGE_UNAVAILABLE = "STORAGE_UNAVAILABLE"


GENERATION_ERROR_MESSAGES = {
    GenerationErrorCode.GENERATION_REQUEST_INVALID: "generation request is invalid",
    GenerationErrorCode.PLAN_WHITELIST_MISSING: "node whitelist is missing",
    GenerationErrorCode.GENERATION_STATE_NOT_ALLOWED: "turn state does not allow generation",
    GenerationErrorCode.MODEL_TIMEOUT: "model call timed out",
    GenerationErrorCode.MODEL_UNAVAILABLE: "model service unavailable",
    GenerationErrorCode.PLAN_OUTPUT_UNSTRUCTURED: "model output is not structured json",
    GenerationErrorCode.PLAN_CONTRACT_VIOLATED: "model output violates plan contract",
    GenerationErrorCode.PLAN_INVALID: "plan failed validation",
    GenerationErrorCode.GENERATION_FAILED: "plan generation failed",
    GenerationErrorCode.PLAN_EVENT_REJECTED: "plan event rejected",
    GenerationErrorCode.STORAGE_UNAVAILABLE: "storage unavailable",
}


@dataclass(frozen=True, slots=True)
class FailureSummary:
    """给第二次尝试用的失败摘要，只保留纠错需要的字段。"""

    code: GenerationErrorCode
    secondary_code: str | None
    location: str | None
    detail: str


__all__ = [
    "GENERATION_ERROR_MESSAGES",
    "FailureSummary",
    "GenerationErrorCode",
]
