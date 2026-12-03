from __future__ import annotations

from enum import StrEnum


class AssessmentLevel(StrEnum):
    """节点判定。unknown 优先：没作答不等于答错。"""

    MASTERED = "mastered"
    NEEDS_REVIEW = "needs_review"
    UNKNOWN = "unknown"


class AssessmentErrorCode(StrEnum):
    TURN_NOT_FOUND = "TURN_NOT_FOUND"
    TURN_NOT_READY = "TURN_NOT_READY"
    UNKNOWN_QUESTION = "UNKNOWN_QUESTION"
    STORAGE_UNAVAILABLE = "STORAGE_UNAVAILABLE"


# 前测是"开始学习前"的动作，DRAFT（还没生成计划）也应允许：
# 学生可以先把起点说清楚，再让系统按起点出计划。
ASSESSABLE_TURN_STATUSES: frozenset[str] = frozenset(
    {"DRAFT", "READY", "RUNNING", "PENDING_GATE", "DONE"}
)

MAX_ANSWERS = 20
