from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, Protocol

from models import TurnStatus
from scheduler.enums import GuardId, GuardMode, SchedulerErrorCode, StepStatus
from scheduler.payloads import (
    EventPayload,
    GateResolvedPayload,
    PlanValidatedPayload,
    StepCompletedPayload,
    StepStartedPayload,
)


class GateLookup(Protocol):
    def submitted(self, gate_id: str) -> bool: ...

    def unsubmitted_exists(self) -> bool: ...

    def belongs_to_turn(self, gate_id: str) -> bool: ...

    def any_exists(self) -> bool: ...


class StepLookup(Protocol):
    def exists(self, order_no: int) -> bool: ...

    def next_order_no(self, order_no: int) -> int | None: ...

    def status(self, order_no: int) -> StepStatus | None: ...


@dataclass(frozen=True, slots=True)
class TransitionContext:
    turn_id: str
    from_state: TurnStatus | None
    turn_seq: int
    payload: EventPayload
    gate_lookup: GateLookup
    step_lookup: StepLookup
    mode: GuardMode
    turn_exists: bool | None = None

    @property
    def online(self) -> bool:
        return self.mode is GuardMode.ONLINE


@dataclass(frozen=True, slots=True)
class GuardResult:
    ok: bool
    code: SchedulerErrorCode | None = None


_OK = GuardResult(True, None)


def _fail(code: SchedulerErrorCode) -> GuardResult:
    return GuardResult(False, code)


class EmptyGateLookup:
    def submitted(self, gate_id: str) -> bool:
        return False

    def unsubmitted_exists(self) -> bool:
        return False

    def belongs_to_turn(self, gate_id: str) -> bool:
        return False

    def any_exists(self) -> bool:
        return False


class EmptyStepLookup:
    def exists(self, order_no: int) -> bool:
        return False

    def next_order_no(self, order_no: int) -> int | None:
        return None

    def status(self, order_no: int) -> StepStatus | None:
        return None


def _g_turn_absent(ctx: TransitionContext) -> GuardResult:
    if not ctx.online:
        return _OK
    if ctx.turn_exists is True:
        return _fail(SchedulerErrorCode.INVALID_TRANSITION)
    return _OK


def _g_plan_validated(ctx: TransitionContext) -> GuardResult:
    payload = ctx.payload
    if not isinstance(payload, PlanValidatedPayload):
        return _fail(SchedulerErrorCode.GUARD_FAILED)
    if not payload.plan_id.strip() or payload.plan_version < 1:
        return _fail(SchedulerErrorCode.GUARD_FAILED)
    return _OK


def _g_has_pending_step(ctx: TransitionContext) -> GuardResult:
    payload = ctx.payload
    if not isinstance(payload, StepStartedPayload):
        return _fail(SchedulerErrorCode.GUARD_FAILED)
    if not ctx.online:
        return _OK
    if ctx.step_lookup.status(payload.order_no) is not StepStatus.PENDING:
        return _fail(SchedulerErrorCode.GUARD_FAILED)
    return _OK


def _step_completed_payload(ctx: TransitionContext) -> StepCompletedPayload | None:
    payload = ctx.payload
    if isinstance(payload, StepCompletedPayload):
        return payload
    return None


def _g_no_next_step(ctx: TransitionContext) -> GuardResult:
    payload = _step_completed_payload(ctx)
    if payload is None:
        return _fail(SchedulerErrorCode.GUARD_FAILED)
    if payload.has_next or payload.next_order_no is not None:
        return _fail(SchedulerErrorCode.GUARD_FAILED)
    if ctx.online and ctx.step_lookup.next_order_no(payload.order_no) is not None:
        return _fail(SchedulerErrorCode.GUARD_FAILED)
    return _OK


def _g_next_step_is_gate(ctx: TransitionContext) -> GuardResult:
    payload = _step_completed_payload(ctx)
    if payload is None:
        return _fail(SchedulerErrorCode.GUARD_FAILED)
    if not payload.has_next or not payload.next_is_gate:
        return _fail(SchedulerErrorCode.GUARD_FAILED)
    if payload.next_order_no is None:
        return _fail(SchedulerErrorCode.GUARD_FAILED)
    if not ctx.online:
        return _OK
    if payload.next_order_no != ctx.step_lookup.next_order_no(payload.order_no):
        return _fail(SchedulerErrorCode.GUARD_FAILED)
    if not ctx.gate_lookup.unsubmitted_exists():
        return _fail(SchedulerErrorCode.GUARD_FAILED)
    return _OK


def _g_next_step_exists(ctx: TransitionContext) -> GuardResult:
    payload = _step_completed_payload(ctx)
    if payload is None:
        return _fail(SchedulerErrorCode.GUARD_FAILED)
    if not payload.has_next or payload.next_is_gate:
        return _fail(SchedulerErrorCode.GUARD_FAILED)
    if payload.next_order_no is None:
        return _fail(SchedulerErrorCode.GUARD_FAILED)
    if not ctx.online:
        return _OK
    if payload.next_order_no != ctx.step_lookup.next_order_no(payload.order_no):
        return _fail(SchedulerErrorCode.GUARD_FAILED)
    return _OK


def _gate_resolved(ctx: TransitionContext) -> GuardResult:
    payload = ctx.payload
    if not isinstance(payload, GateResolvedPayload):
        return _fail(SchedulerErrorCode.GUARD_FAILED)
    if not ctx.online:
        if payload.gate_submitted:
            return _OK
        return _fail(SchedulerErrorCode.GATE_NOT_RESOLVED)
    if payload.gate_id is not None:
        if not ctx.gate_lookup.belongs_to_turn(payload.gate_id):
            return _fail(SchedulerErrorCode.GATE_NOT_RESOLVED)
        if not ctx.gate_lookup.submitted(payload.gate_id):
            return _fail(SchedulerErrorCode.GATE_NOT_RESOLVED)
        return _OK
    if not ctx.gate_lookup.any_exists():
        return _fail(SchedulerErrorCode.GATE_NOT_RESOLVED)
    if ctx.gate_lookup.unsubmitted_exists():
        return _fail(SchedulerErrorCode.GATE_NOT_RESOLVED)
    return _OK


def _g_gate_submitted_with_next(ctx: TransitionContext) -> GuardResult:
    payload = ctx.payload
    if not isinstance(payload, GateResolvedPayload):
        return _fail(SchedulerErrorCode.GUARD_FAILED)
    if not payload.has_next:
        return _fail(SchedulerErrorCode.GUARD_FAILED)
    if payload.next_is_gate and payload.next_order_no is None:
        return _fail(SchedulerErrorCode.GUARD_FAILED)
    return _gate_resolved(ctx)


def _g_gate_submitted_no_next(ctx: TransitionContext) -> GuardResult:
    payload = ctx.payload
    if not isinstance(payload, GateResolvedPayload):
        return _fail(SchedulerErrorCode.GUARD_FAILED)
    if payload.has_next:
        return _fail(SchedulerErrorCode.GUARD_FAILED)
    return _gate_resolved(ctx)


def _g_plan_approval_required(ctx: TransitionContext) -> GuardResult:
    """计划级门禁开关：只认计划事件里的声明，回放同样可判定。"""
    payload = ctx.payload
    if not isinstance(payload, PlanValidatedPayload):
        return _fail(SchedulerErrorCode.GUARD_FAILED)
    if not payload.require_plan_approval:
        return _fail(SchedulerErrorCode.GUARD_FAILED)
    return _OK


def _g_plan_approval_granted(ctx: TransitionContext) -> GuardResult:
    """教师放行计划：payload 声明 + 回放只看事件，在线再确认 gate 存在。"""
    payload = ctx.payload
    if not isinstance(payload, GateResolvedPayload):
        return _fail(SchedulerErrorCode.GUARD_FAILED)
    if payload.gate_kind != "PLAN_APPROVAL":
        return _fail(SchedulerErrorCode.GUARD_FAILED)
    if not payload.gate_submitted or payload.has_next:
        return _fail(SchedulerErrorCode.GATE_NOT_RESOLVED)
    if ctx.online and not ctx.gate_lookup.any_exists():
        return _fail(SchedulerErrorCode.GATE_NOT_RESOLVED)
    return _OK


def _g_always(ctx: TransitionContext) -> GuardResult:
    return _OK


GUARDS: dict[GuardId, Callable[[TransitionContext], GuardResult]] = {
    GuardId.G_TURN_ABSENT: _g_turn_absent,
    GuardId.G_PLAN_VALIDATED: _g_plan_validated,
    GuardId.G_HAS_PENDING_STEP: _g_has_pending_step,
    GuardId.G_NO_NEXT_STEP: _g_no_next_step,
    GuardId.G_NEXT_STEP_IS_GATE: _g_next_step_is_gate,
    GuardId.G_NEXT_STEP_EXISTS: _g_next_step_exists,
    GuardId.G_GATE_SUBMITTED_WITH_NEXT: _g_gate_submitted_with_next,
    GuardId.G_GATE_SUBMITTED_NO_NEXT: _g_gate_submitted_no_next,
    GuardId.G_PLAN_APPROVAL_REQUIRED: _g_plan_approval_required,
    GuardId.G_PLAN_APPROVAL_GRANTED: _g_plan_approval_granted,
    GuardId.G_ALWAYS: _g_always,
}

assert set(GUARDS) == set(GuardId)