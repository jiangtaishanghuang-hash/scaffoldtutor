from __future__ import annotations

from dataclasses import dataclass, field

from evaluations.enums import BreakerState, EvaluationSource, EvaluationState


@dataclass(frozen=True)
class EvaluationRow:
    evaluation_id: str
    turn_id: str
    state: EvaluationState
    source: EvaluationSource
    score: int | None
    comment: str | None
    feedback: str | None
    evidence_refs: list[str]
    invalidated_reason: str | None
    created_by: str
    created_at: str
    updated_at: str
    confirmed_by: str | None
    confirmed_at: str | None
    # 降级草稿（B2）：degraded=True 时评分必为 None，degrade_reason 说明成因。
    degraded: bool = False
    degrade_reason: str | None = None
    evidence_hit_rate: float | None = None
    # B4 批改差异率：AI 起草时的分数快照（终审不覆盖），降级草稿为 None。
    ai_score: int | None = None
    evidence_pins: list[dict[str, str]] = field(default_factory=list)


@dataclass(frozen=True)
class RuleDraft:
    """规则预批改的产物：只给可核对的描述，绝不给评分。"""

    comment: str | None
    feedback: str
    material_insufficient: bool


@dataclass(frozen=True)
class BreakerRow:
    scope_id: str
    state: BreakerState
    failure_count: int
    success_count: int
    opened_at: str | None
    updated_at: str


@dataclass(frozen=True)
class EvidenceRef:
    code: str
    kind: str
    ref_id: str
    label: str
    occurred_at: str


@dataclass(frozen=True)
class EvaluationDraftOutcome:
    evaluation: EvaluationRow
    breaker: BreakerRow
    invalid_refs: list[str] = field(default_factory=list)
