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


class EvaluationErrorCode(StrEnum):
    TURN_ABSENT = "TURN_ABSENT"
    EVALUATION_NOT_FOUND = "EVALUATION_NOT_FOUND"
    EVALUATION_NOT_VISIBLE = "EVALUATION_NOT_VISIBLE"
    EVALUATION_NOT_DRAFT = "EVALUATION_NOT_DRAFT"
    EMPTY_EVIDENCE = "EMPTY_EVIDENCE"
    EVIDENCE_INVALID = "EVIDENCE_INVALID"
    BREAKER_OPEN = "BREAKER_OPEN"
