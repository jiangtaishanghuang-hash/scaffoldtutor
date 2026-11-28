from __future__ import annotations

from enum import StrEnum


class EvaluationState(StrEnum):
    DRAFT = "draft"
    CONFIRMED = "confirmed"
    INVALIDATED = "invalidated"


class EvaluationSource(StrEnum):
    AI = "ai"
    TEACHER = "teacher"


class BreakerState(StrEnum):
    CLOSED = "CLOSED"
    HALF_OPEN = "HALF_OPEN"
    OPEN = "OPEN"


class DegradeReason(StrEnum):
    """降级草稿的成因：降级不是失败，是"批改不停"的出口（规格 5.2）。"""

    BREAKER_OPEN = "breaker_open"
    EVIDENCE_INVALID = "evidence_invalid"
    MATERIAL_INSUFFICIENT = "material_insufficient"
    BREAKER_UNREADABLE = "breaker_unreadable"


class EvaluationErrorCode(StrEnum):
    TURN_ABSENT = "TURN_ABSENT"
    EVALUATION_NOT_FOUND = "EVALUATION_NOT_FOUND"
    EVALUATION_NOT_VISIBLE = "EVALUATION_NOT_VISIBLE"
    EVALUATION_NOT_DRAFT = "EVALUATION_NOT_DRAFT"
    EMPTY_EVIDENCE = "EMPTY_EVIDENCE"
    EVIDENCE_INVALID = "EVIDENCE_INVALID"
    BREAKER_OPEN = "BREAKER_OPEN"
