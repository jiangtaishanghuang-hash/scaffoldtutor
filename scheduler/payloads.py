from __future__ import annotations

from typing import Literal, Union

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from scheduler.enums import SchedulerErrorCode, TurnEvent
from scheduler.errors import SchedulerError
from scheduler.transitions import normalize_event_type


class _BasePayload(BaseModel):
    model_config = ConfigDict(extra="forbid")


class TurnCreatedPayload(_BasePayload):
    student_id: str
    topic: str
    # 计划级人工门禁开关：建回合时声明，PLAN_VALIDATED 之后停在
    # PENDING_GATE，等教师批准。默认关闭，旧事件与该字段缺省等价。
    require_plan_approval: bool = False

    @model_validator(mode="after")
    def _non_blank(self) -> "TurnCreatedPayload":
        if not self.student_id.strip():
            raise ValueError("student_id must not be blank")
        if not self.topic.strip():
            raise ValueError("topic must not be blank")
        return self


class PlanNodePayload(_BasePayload):
    node_id: str
    node_ref: str
    title: str | None = Field(default=None, max_length=200)

    @model_validator(mode="after")
    def _non_blank(self) -> "PlanNodePayload":
        if not self.node_id.strip():
            raise ValueError("node_id must not be blank")
        if not self.node_ref.strip():
            raise ValueError("node_ref must not be blank")
        return self


class PlanDependencyPayload(_BasePayload):
    from_node: str
    to_node: str


class PlanValidatedPayload(_BasePayload):
    plan_id: str
    plan_version: int = Field(ge=1)
    # 计划内容跟着事件一起落库：执行图（steps）是这份内容的投影，
    # 只存 plan_id 的话，回放与材料化都无从重建"当时计划长什么样"。
    # 字段与 plan/schema.py 对齐，但不直接 import：scheduler 是被 plan 依赖的
    # 底层包，反向 import 会把依赖图拧成一个环。
    nodes: list[PlanNodePayload] = Field(default_factory=list)
    dependencies: list[PlanDependencyPayload] = Field(default_factory=list)
    # 必须随计划事件落库：回放时守卫只看事件，不再查 turns 表。
    require_plan_approval: bool = False

    @model_validator(mode="after")
    def _non_blank(self) -> "PlanValidatedPayload":
        if not self.plan_id.strip():
            raise ValueError("plan_id must not be blank")
        return self


class StepStartedPayload(_BasePayload):
    order_no: int = Field(ge=1)


class StepCompletedPayload(_BasePayload):
    order_no: int = Field(ge=1)
    has_next: bool
    next_is_gate: bool = False
    next_order_no: int | None = None

    @model_validator(mode="after")
    def _check(self) -> "StepCompletedPayload":
        if self.has_next:
            if self.next_order_no is None or self.next_order_no <= self.order_no:
                raise ValueError("next_order_no must be greater than order_no")
        elif self.next_order_no is not None:
            raise ValueError("next_order_no must be None when has_next is False")
        return self


class GateResolvedPayload(_BasePayload):
    gate_id: str | None = None
    gate_submitted: bool = False
    has_next: bool
    next_is_gate: bool = False
    next_order_no: int | None = None
    # STEP = 步骤间的思考闸门（既有语义）；PLAN_APPROVAL = 计划级人工门禁。
    gate_kind: Literal["STEP", "PLAN_APPROVAL"] = "STEP"

    @model_validator(mode="after")
    def _check(self) -> "GateResolvedPayload":
        if self.has_next:
            if self.next_order_no is None:
                raise ValueError("next_order_no required when has_next")
        elif self.next_order_no is not None:
            raise ValueError("next_order_no must be None when has_next is False")
        return self


class TurnFailedPayload(_BasePayload):
    reason: str = Field(min_length=1, max_length=200)


class StepCreatedPayload(_BasePayload):
    order_no: int = Field(ge=1)
    node_ref: str

    @model_validator(mode="after")
    def _non_blank(self) -> "StepCreatedPayload":
        if not self.node_ref.strip():
            raise ValueError("node_ref must not be blank")
        return self


class GateCreatedPayload(_BasePayload):
    # 步骤闸门的 order_no 从 1 起；计划级门禁没有步骤，用 0。
    order_no: int = Field(ge=0)
    gate_id: str

    @model_validator(mode="after")
    def _non_blank(self) -> "GateCreatedPayload":
        if not self.gate_id.strip():
            raise ValueError("gate_id must not be blank")
        return self


class HintShownPayload(_BasePayload):
    level: int = Field(ge=1, le=3)
    order_no: int = Field(ge=1)
    gate_id: str | None = None
    node_ref: str | None = None


class GateRejectedPayload(_BasePayload):
    gate_id: str
    reason: str = Field(min_length=1, max_length=200)
    node_ref: str | None = None
    attempt: int | None = Field(default=None, ge=1)

    @model_validator(mode="after")
    def _non_blank(self) -> "GateRejectedPayload":
        if not self.gate_id.strip():
            raise ValueError("gate_id must not be blank")
        if not self.reason.strip():
            raise ValueError("reason must not be blank")
        return self


STEP_FAILED_REASON_CODES: frozenset[str] = frozenset(
    {"judge_failed", "answer_invalid", "step_aborted"}
)


class StepFailedPayload(_BasePayload):
    node_ref: str
    reason_code: str
    failed_seq: int = Field(ge=1)

    @model_validator(mode="after")
    def _non_blank(self) -> "StepFailedPayload":
        if not self.node_ref.strip():
            raise ValueError("node_ref must not be blank")
        if not self.reason_code.strip():
            raise ValueError("reason_code must not be blank")
        if self.reason_code not in STEP_FAILED_REASON_CODES:
            raise ValueError(
                f"reason_code must be one of {sorted(STEP_FAILED_REASON_CODES)}"
            )
        return self


class EvaluationInvalidatedPayload(_BasePayload):
    evaluation_id: str
    reason: str = Field(min_length=1, max_length=200)
    invalid_refs: list[str] = Field(default_factory=list)
    breaker_state: str = Field(default="OPEN", max_length=16)

    @model_validator(mode="after")
    def _non_blank(self) -> "EvaluationInvalidatedPayload":
        if not self.evaluation_id.strip():
            raise ValueError("evaluation_id must not be blank")
        if not self.reason.strip():
            raise ValueError("reason must not be blank")
        return self


HINT_SAFETY_REASON_CODES: frozenset[str] = frozenset(
    {"code_leak", "answer_leak", "walkthrough", "too_long", "empty_hint"}
)


class HintRejectedPayload(_BasePayload):
    """提示被安全闸拦下的留痕：只记闸门与原因，不记被拦文本。"""

    level: int = Field(ge=1, le=3)
    reason_code: str
    gate: str = Field(min_length=1, max_length=32)

    @model_validator(mode="after")
    def _known_reason(self) -> "HintRejectedPayload":
        if self.reason_code not in HINT_SAFETY_REASON_CODES:
            raise ValueError(
                f"reason_code must be one of {sorted(HINT_SAFETY_REASON_CODES)}"
            )
        if not self.gate.strip():
            raise ValueError("gate must not be blank")
        return self


class WorkSubmittedPayload(_BasePayload):
    """学生提交物入库：只记引用与体量，正文进 submissions 表。"""

    submission_id: str = Field(min_length=1, max_length=64)
    char_count: int = Field(ge=1, le=4000)
    node_ref: str | None = Field(default=None, max_length=64)

    @model_validator(mode="after")
    def _non_blank(self) -> "WorkSubmittedPayload":
        if not self.submission_id.strip():
            raise ValueError("submission_id must not be blank")
        if self.node_ref is not None and not self.node_ref.strip():
            raise ValueError("node_ref must not be blank when provided")
        return self


class AssessmentRecordedPayload(_BasePayload):
    """前测入库：只记引用与节点数，答案原文进 assessments 表。"""

    assessment_ids: list[str] = Field(min_length=1, max_length=12)
    node_count: int = Field(ge=1, le=12)

    @model_validator(mode="after")
    def _non_blank(self) -> "AssessmentRecordedPayload":
        for assessment_id in self.assessment_ids:
            if not assessment_id.strip():
                raise ValueError("assessment_id must not be blank")
        if len(self.assessment_ids) != self.node_count:
            raise ValueError("node_count must equal the number of assessment_ids")
        return self


class PathAdjustedPayload(_BasePayload):
    """路径调整被批准：只记调整事实与计数，明细在 path_adjustments 表。

    不把每个节点的动作塞进事件，是为了让事件流保持"发生了什么"的粒度；
    要看"具体跳过了哪些节点"去读调整记录。
    """

    adjustment_id: str = Field(min_length=1, max_length=64)
    version: int = Field(ge=1)
    node_count: int = Field(ge=0, le=64)

    @model_validator(mode="after")
    def _non_blank(self) -> "PathAdjustedPayload":
        if not self.adjustment_id.strip():
            raise ValueError("adjustment_id must not be blank")
        return self


EventPayload = Union[
    TurnCreatedPayload,
    PlanValidatedPayload,
    StepStartedPayload,
    StepCompletedPayload,
    GateResolvedPayload,
    TurnFailedPayload,
    StepCreatedPayload,
    GateCreatedPayload,
    HintShownPayload,
    GateRejectedPayload,
    StepFailedPayload,
    EvaluationInvalidatedPayload,
    HintRejectedPayload,
    WorkSubmittedPayload,
    AssessmentRecordedPayload,
    PathAdjustedPayload,
]


_PAYLOAD_TYPES: dict[TurnEvent, type[_BasePayload]] = {
    TurnEvent.TURN_CREATED: TurnCreatedPayload,
    TurnEvent.PLAN_VALIDATED: PlanValidatedPayload,
    TurnEvent.STEP_STARTED: StepStartedPayload,
    TurnEvent.STEP_COMPLETED: StepCompletedPayload,
    TurnEvent.GATE_RESOLVED: GateResolvedPayload,
    TurnEvent.TURN_FAILED: TurnFailedPayload,
    TurnEvent.STEP_CREATED: StepCreatedPayload,
    TurnEvent.GATE_CREATED: GateCreatedPayload,
    TurnEvent.HINT_SHOWN: HintShownPayload,
    TurnEvent.GATE_REJECTED: GateRejectedPayload,
    TurnEvent.PLAN_GATE_REJECTED: GateRejectedPayload,
    TurnEvent.STEP_FAILED: StepFailedPayload,
    TurnEvent.EVALUATION_INVALIDATED: EvaluationInvalidatedPayload,
    TurnEvent.HINT_REJECTED: HintRejectedPayload,
    TurnEvent.WORK_SUBMITTED: WorkSubmittedPayload,
    TurnEvent.ASSESSMENT: AssessmentRecordedPayload,
    TurnEvent.PATH_ADJUSTED: PathAdjustedPayload,
}



def parse(event_type: object, raw: object) -> EventPayload:
    event = normalize_event_type(event_type)
    model_cls = _PAYLOAD_TYPES[event]
    try:
        return model_cls.model_validate(raw)
    except ValidationError as exc:
        raise SchedulerError(SchedulerErrorCode.INVALID_TRANSITION) from exc