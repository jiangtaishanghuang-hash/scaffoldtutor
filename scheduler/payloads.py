from __future__ import annotations

from typing import Union

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from scheduler.enums import SchedulerErrorCode, TurnEvent
from scheduler.errors import SchedulerError
from scheduler.transitions import normalize_event_type


class _BasePayload(BaseModel):
    model_config = ConfigDict(extra="forbid")


class TurnCreatedPayload(_BasePayload):
    student_id: str
    topic: str

    @model_validator(mode="after")
    def _non_blank(self) -> "TurnCreatedPayload":
        if not self.student_id.strip():
            raise ValueError("student_id must not be blank")
        if not self.topic.strip():
            raise ValueError("topic must not be blank")
        return self


class PlanValidatedPayload(_BasePayload):
    plan_id: str
    plan_version: int = Field(ge=1)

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


EventPayload = Union[
    TurnCreatedPayload,
    PlanValidatedPayload,
    StepStartedPayload,
    StepCompletedPayload,
    GateResolvedPayload,
    TurnFailedPayload,
]


_PAYLOAD_TYPES: dict[TurnEvent, type[_BasePayload]] = {
    TurnEvent.TURN_CREATED: TurnCreatedPayload,
    TurnEvent.PLAN_VALIDATED: PlanValidatedPayload,
    TurnEvent.STEP_STARTED: StepStartedPayload,
    TurnEvent.STEP_COMPLETED: StepCompletedPayload,
    TurnEvent.GATE_RESOLVED: GateResolvedPayload,
    TurnEvent.TURN_FAILED: TurnFailedPayload,
}



def parse(event_type: object, raw: object) -> EventPayload:
    event = normalize_event_type(event_type)
    model_cls = _PAYLOAD_TYPES[event]
    try:
        return model_cls.model_validate(raw)
    except ValidationError as exc:
        raise SchedulerError(SchedulerErrorCode.INVALID_TRANSITION) from exc