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
