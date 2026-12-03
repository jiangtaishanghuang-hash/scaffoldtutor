from __future__ import annotations

from enum import StrEnum


class SubmissionErrorCode(StrEnum):
    TURN_NOT_FOUND = "TURN_NOT_FOUND"
    TURN_NOT_READY = "TURN_NOT_READY"
    STORAGE_UNAVAILABLE = "STORAGE_UNAVAILABLE"


# 允许提交的回合状态：还没生成计划（DRAFT）时没有可挂靠的节点，
# 失败/取消的回合也不该再收作业。
SUBMITTABLE_TURN_STATUSES: frozenset[str] = frozenset(
    {"READY", "RUNNING", "PENDING_GATE", "DONE"}
)

MAX_CONTENT_CHARS = 4000
