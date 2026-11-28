from __future__ import annotations

from enum import IntEnum, StrEnum

MAX_HINT_LEVEL = 3

# 第 2 级提示之后必须进闸门：这是"两次必进闸门"的唯一权威数字。
GATE_AFTER_LEVEL = 2


class SafetyGate(StrEnum):
    """三道安全闸的标识；落事件时用 `gate` 字段记录是哪一道拦下的。"""

    CODE = "code"
    ANSWER = "answer"
    SHAPE = "shape"


class HintErrorCode(StrEnum):
    TURN_NOT_FOUND = "TURN_NOT_FOUND"
    TURN_NOT_RUNNING = "TURN_NOT_RUNNING"
    HINT_GATE_PENDING = "HINT_GATE_PENDING"
    HINTS_EXHAUSTED = "HINTS_EXHAUSTED"
    GATE_NOT_FOUND = "GATE_NOT_FOUND"
    GATE_ALREADY_SUBMITTED = "GATE_ALREADY_SUBMITTED"
    REFLECTION_TOO_SHORT = "REFLECTION_TOO_SHORT"
    REFLECTION_TOO_LONG = "REFLECTION_TOO_LONG"
    STORAGE_UNAVAILABLE = "STORAGE_UNAVAILABLE"


class GateState(StrEnum):
    PENDING = "PENDING_GATE"
    SUBMITTED = "SUBMITTED"


class HintLevel(IntEnum):
    """提示等级：1 方向 / 2 定位 / 3 线索（闸门之后）。"""

    DIRECTION = 1
    LOCATE = 2
    CLUE = 3
