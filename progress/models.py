from __future__ import annotations

from dataclasses import dataclass, field

from progress.enums import ProgressLevel


@dataclass(frozen=True)
class NodeProgress:
    """一个知识点的状态摘要：判断结果 + 支撑它的事实计数。

    sources 是给人读的证据来源（如 `assessment:needs_review`、`step:done`），
    列表顺序固定，保证两次重算的字符串完全一致。
    """

    node_ref: str
    title: str | None
    level: ProgressLevel
    evidence_count: int
    updated_at: str | None
    sources: tuple[str, ...] = field(default_factory=tuple)
    step_status: str | None = None
    assessment_level: str | None = None
    hint_count: int = 0
    failed_count: int = 0
    submission_count: int = 0


@dataclass(frozen=True)
class ProgressSummary:
    """整回合的摘要：节点按首次出现顺序（计划顺序）排列。"""

    turn_id: str
    nodes: tuple[NodeProgress, ...] = field(default_factory=tuple)
    updated_at: str | None = None
