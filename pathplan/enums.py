from __future__ import annotations

from enum import StrEnum


class PathAction(StrEnum):
    """对某个知识点的建议动作。顺序即学生端展示顺序。"""

    REVIEW = "review"  # 需要复习
    ASSESS = "assess"  # 证据不足，先取证
    CONTINUE = "continue"  # 正在学，继续
    NORMAL = "normal"  # 按计划正常学
    SKIP = "skip"  # 已掌握且先修条件满足，可跳过
    CHECKPOINT = "checkpoint"  # 已掌握且先修完成，保留主线并做掌握检查


class PathAdjustmentState(StrEnum):
    PROPOSED = "proposed"
    APPROVED = "approved"
    REJECTED = "rejected"


class PathErrorCode(StrEnum):
    TURN_NOT_FOUND = "TURN_NOT_FOUND"
    ADJUSTMENT_NOT_FOUND = "ADJUSTMENT_NOT_FOUND"
    ADJUSTMENT_NOT_PROPOSED = "ADJUSTMENT_NOT_PROPOSED"
    EMPTY_PATH = "EMPTY_PATH"
    STORAGE_UNAVAILABLE = "STORAGE_UNAVAILABLE"


MAX_NOTE_CHARS = 500
