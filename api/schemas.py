from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from models import TurnStatus


class HealthResponse(BaseModel):
    status: Literal["ok", "degraded"]
    storage: Literal["ready", "unavailable"]


class TurnCreateRequest(BaseModel):
    student_id: str = Field(min_length=1, max_length=64)
    topic: str = Field(min_length=1, max_length=500)

    @field_validator("student_id", "topic")
    @classmethod
    def _reject_blank(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("must not be blank")
        return stripped


class TurnResponse(BaseModel):
    turn_id: str
    student_id: str
    topic: str
    status: TurnStatus


class TurnDetailTurn(BaseModel):
    id: str
    student_id: str
    plan_version: int | None = None
    status: TurnStatus
    created_at: str


class TurnDetailEvents(BaseModel):
    count: int
    last_seq: int


class TurnDetailGate(BaseModel):
    status: str


class TurnDetailResponse(BaseModel):
    turn: TurnDetailTurn
    steps: list[dict[str, object]] = Field(default_factory=list)
    events: TurnDetailEvents
    gate: TurnDetailGate | None = None


class TurnEventItem(BaseModel):
    event_id: str
    type: str
    payload: dict[str, object]
    seq: int
    created_at: str


class ErrorDetail(BaseModel):
    code: str
    message: str


class ErrorResponse(BaseModel):
    error: ErrorDetail

class PlanVersionCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    mode: Literal["suggest", "direct"]
    plan: dict[str, object]
    reason: str | None = Field(default=None, max_length=500)


class PlanVersionRollbackRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reason: str | None = Field(default=None, max_length=500)


class PlanVersionView(BaseModel):
    version: int
    status: str
    source: str
    content_state: str
    reason: str | None = None
    created_by: str | None = None
    created_at: str | None = None
    applied_at: str | None = None
    superseded_by: int | None = None
    rebased_from: int | None = None
    node_count: int = 0
    dependency_count: int = 0


class PlanVersionListResponse(BaseModel):
    turn_id: str
    current_plan_version: int | None = None
    turn_status: str
    versions: list[PlanVersionView] = Field(default_factory=list)


class DiffNodeItem(BaseModel):
    node_id: str
    node_ref: str | None = None
    title: str | None = None


class DiffNodeModified(BaseModel):
    node_id: str
    changes: dict[str, dict[str, object]]


class DiffDependency(BaseModel):
    from_node: str
    to_node: str


class PlanDiffNodes(BaseModel):
    added: list[DiffNodeItem] = Field(default_factory=list)
    removed: list[DiffNodeItem] = Field(default_factory=list)
    modified: list[DiffNodeModified] = Field(default_factory=list)


class PlanDiffDependencies(BaseModel):
    added: list[DiffDependency] = Field(default_factory=list)
    removed: list[DiffDependency] = Field(default_factory=list)


class PlanDiffResponse(BaseModel):
    turn_id: str
    from_version: int
    to_version: int
    available: bool
    from_content_state: str
    to_content_state: str
    nodes: PlanDiffNodes
    dependencies: PlanDiffDependencies
    summary: dict[str, int]


class CurrentPlanBody(BaseModel):
    plan_id: str | None = None
    nodes: list[dict[str, object]] = Field(default_factory=list)
    dependencies: list[dict[str, object]] = Field(default_factory=list)


class CurrentPlanResponse(BaseModel):
    turn_id: str
    plan_version: int | None = None
    content_state: str
    available: bool
    plan: CurrentPlanBody
    source: str | None = None
    applied_at: str | None = None


class TeacherTurnItem(BaseModel):
    turn_id: str
    student_id: str
    student_name: str
    topic: str
    status: str
    plan_version: int | None = None
    updated_at: str


class TeacherTurnListResponse(BaseModel):
    turns: list[TeacherTurnItem] = Field(default_factory=list)