from __future__ import annotations

from enum import StrEnum


class ProgressLevel(StrEnum):
    """节点状态。顺序即"证据强度"，前端按此排序展示。

    insufficient 只在"这个节点既没有步骤、也没有任何学习证据"时出现——
    "还没学到"与"学过但没考过"是两件事，不能合并成同一个灰点。
    """

    MASTERED = "mastered"
    NEEDS_REVIEW = "needs_review"
    IN_PROGRESS = "in_progress"
    NOT_STARTED = "not_started"
    INSUFFICIENT = "insufficient"


# 判定阈值：与 curriculum/path_rules.yaml 的 conflict.downgrade_mastered_when 对齐，
# 但写在代码里，避免改一处 yaml 就让摘要口径漂移。
FAILED_DOWNGRADE_THRESHOLD = 2
HINT_DOWNGRADE_THRESHOLD = 3
