from __future__ import annotations

from enum import StrEnum


class PlanVersionStatus(StrEnum):
    PENDING = "pending"
    APPLIED = "applied"
    SUPERSEDED = "superseded"


class PlanVersionSource(StrEnum):
    INITIAL = "initial"
    SUGGEST = "suggest"
    DIRECT = "direct"
    ROLLBACK = "rollback"
    REVISE = "revise"


class ContentState(StrEnum):
    COMPLETE = "complete"
    METADATA_ONLY = "metadata_only"


class ApplyReason(StrEnum):
    APPLIED = "APPLIED"
    ALREADY_APPLIED = "ALREADY_APPLIED"
    NO_PENDING = "NO_PENDING"
    TURN_TERMINAL = "TURN_TERMINAL"
    TURN_ABSENT = "TURN_ABSENT"
    STORAGE_SKIPPED = "STORAGE_SKIPPED"