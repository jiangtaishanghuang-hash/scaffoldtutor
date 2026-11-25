from __future__ import annotations

from dataclasses import dataclass, field

from plan_version.enums import (
    ApplyReason,
    ContentState,
    MaterializeReason,
    PlanVersionSource,
    PlanVersionStatus,
)


@dataclass(frozen=True, slots=True)
class PlanVersionRecord:
    version_id: str
    turn_id: str
    version: int
    status: PlanVersionStatus
    source: PlanVersionSource
    plan_content: str
    content_state: ContentState
    reason: str | None
    created_by: str
    created_at: str
    applied_at: str | None = None
    superseded_by: int | None = None
    rebased_from: int | None = None


@dataclass(frozen=True, slots=True)
class PlanVersionView:
    version: int
    status: str
    source: str
    content_state: str
    node_count: int
    dependency_count: int
    applied_at: str | None = None
    reason: str | None = None
    created_by: str | None = None
    created_at: str | None = None
    superseded_by: int | None = None
    rebased_from: int | None = None


@dataclass(frozen=True, slots=True)
class PlanDiff:
    from_version: int
    to_version: int
    available: bool
    node_added: tuple[dict[str, object], ...] = ()
    node_removed: tuple[dict[str, object], ...] = ()
    node_modified: tuple[dict[str, object], ...] = ()
    dependency_added: tuple[dict[str, object], ...] = ()
    dependency_removed: tuple[dict[str, object], ...] = ()
    summary: dict[str, int] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class ApplyOutcome:
    turn_id: str
    applied: bool
    version: int | None
    previous_version: int | None
    reason: ApplyReason


@dataclass(frozen=True, slots=True)
class StepRecord:
    step_id: str
    turn_id: str
    node_ref: str | None
    status: str
    order_no: int
    created_at: str


@dataclass(frozen=True, slots=True)
class GateRecord:
    gate_id: str
    turn_id: str
    state: str
    order_no: int
    submitted_at: str | None
    payload_ref: str | None


@dataclass(frozen=True, slots=True)
class MaterializeOutcome:
    turn_id: str
    materialized: bool
    version: int | None
    steps_created: int
    reason: MaterializeReason