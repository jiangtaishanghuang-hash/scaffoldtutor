from __future__ import annotations

from dataclasses import dataclass

from models import TurnStatus
from scheduler.enums import (
    GuardId,
    SchedulerErrorCode,
    StepsEffect,
    TransitionCode,
    TurnEvent,
)
from scheduler.errors import SchedulerError


@dataclass(frozen=True, slots=True)
class Transition:
    code: TransitionCode
    from_state: TurnStatus | None
    event: TurnEvent
    to_state: TurnStatus
    guard: GuardId
    steps_effect: StepsEffect


TRANSITIONS: dict[tuple[TurnStatus | None, TurnEvent], tuple[Transition, ...]] = {
    (None, TurnEvent.TURN_CREATED): (
        Transition(
            TransitionCode.TR_01,
            None,
            TurnEvent.TURN_CREATED,
            TurnStatus.DRAFT,
            GuardId.G_TURN_ABSENT,
            StepsEffect.NONE,
        ),
    ),
    (TurnStatus.DRAFT, TurnEvent.PLAN_VALIDATED): (
        # 开启“计划需教师确认”的回合：计划写完先停在待确认，
        # 教师放行后才进入 READY；默认开关关闭时落到下面的 TR_02。
        Transition(
            TransitionCode.TR_13,
            TurnStatus.DRAFT,
            TurnEvent.PLAN_VALIDATED,
            TurnStatus.PENDING_GATE,
            GuardId.G_PLAN_APPROVAL_REQUIRED,
            StepsEffect.NONE,
        ),
        Transition(
            TransitionCode.TR_02,
            TurnStatus.DRAFT,
            TurnEvent.PLAN_VALIDATED,
            TurnStatus.READY,
            GuardId.G_PLAN_VALIDATED,
            StepsEffect.NONE,
        ),
    ),
    (TurnStatus.READY, TurnEvent.STEP_STARTED): (
        Transition(
            TransitionCode.TR_03,
            TurnStatus.READY,
            TurnEvent.STEP_STARTED,
            TurnStatus.RUNNING,
            GuardId.G_HAS_PENDING_STEP,
            StepsEffect.START_STEP,
        ),
    ),
    (TurnStatus.RUNNING, TurnEvent.STEP_COMPLETED): (
        Transition(
            TransitionCode.TR_06,
            TurnStatus.RUNNING,
            TurnEvent.STEP_COMPLETED,
            TurnStatus.DONE,
            GuardId.G_NO_NEXT_STEP,
            StepsEffect.COMPLETE_CURRENT,
        ),
        Transition(
            TransitionCode.TR_05,
            TurnStatus.RUNNING,
            TurnEvent.STEP_COMPLETED,
            TurnStatus.PENDING_GATE,
            GuardId.G_NEXT_STEP_IS_GATE,
            StepsEffect.COMPLETE_CURRENT,
        ),
        Transition(
            TransitionCode.TR_04,
            TurnStatus.RUNNING,
            TurnEvent.STEP_COMPLETED,
            TurnStatus.RUNNING,
            GuardId.G_NEXT_STEP_EXISTS,
            StepsEffect.COMPLETE_AND_START_NEXT,
        ),
    ),
    (TurnStatus.PENDING_GATE, TurnEvent.PLAN_GATE_REJECTED): (
        # 教师驳回计划级门禁：退回 DRAFT，学生可重新生成；
        # 步骤闸门仍走 GATE_REJECTED（非迁移），两者不能混用。
        Transition(
            TransitionCode.TR_15,
            TurnStatus.PENDING_GATE,
            TurnEvent.PLAN_GATE_REJECTED,
            TurnStatus.DRAFT,
            GuardId.G_ALWAYS,
            StepsEffect.NONE,
        ),
    ),
    (TurnStatus.PENDING_GATE, TurnEvent.GATE_RESOLVED): (
        # 计划级放行优先于步骤闸门：gate_kind 决定走哪条迁移。
        Transition(
            TransitionCode.TR_14,
            TurnStatus.PENDING_GATE,
            TurnEvent.GATE_RESOLVED,
            TurnStatus.READY,
            GuardId.G_PLAN_APPROVAL_GRANTED,
            StepsEffect.PLAN_APPROVAL,
        ),
        Transition(
            TransitionCode.TR_08,
            TurnStatus.PENDING_GATE,
            TurnEvent.GATE_RESOLVED,
            TurnStatus.DONE,
            GuardId.G_GATE_SUBMITTED_NO_NEXT,
            StepsEffect.NONE,
        ),
        Transition(
            TransitionCode.TR_07,
            TurnStatus.PENDING_GATE,
            TurnEvent.GATE_RESOLVED,
            TurnStatus.RUNNING,
            GuardId.G_GATE_SUBMITTED_WITH_NEXT,
            StepsEffect.START_STEP,
        ),
    ),
    (TurnStatus.DRAFT, TurnEvent.TURN_FAILED): (
        Transition(
            TransitionCode.TR_09,
            TurnStatus.DRAFT,
            TurnEvent.TURN_FAILED,
            TurnStatus.FAILED,
            GuardId.G_ALWAYS,
            StepsEffect.NONE,
        ),
    ),
    (TurnStatus.READY, TurnEvent.TURN_FAILED): (
        Transition(
            TransitionCode.TR_10,
            TurnStatus.READY,
            TurnEvent.TURN_FAILED,
            TurnStatus.FAILED,
            GuardId.G_ALWAYS,
            StepsEffect.NONE,
        ),
    ),
    (TurnStatus.RUNNING, TurnEvent.TURN_FAILED): (
        Transition(
            TransitionCode.TR_11,
            TurnStatus.RUNNING,
            TurnEvent.TURN_FAILED,
            TurnStatus.FAILED,
            GuardId.G_ALWAYS,
            StepsEffect.NONE,
        ),
    ),
    (TurnStatus.PENDING_GATE, TurnEvent.TURN_FAILED): (
        Transition(
            TransitionCode.TR_12,
            TurnStatus.PENDING_GATE,
            TurnEvent.TURN_FAILED,
            TurnStatus.FAILED,
            GuardId.G_ALWAYS,
            StepsEffect.NONE,
        ),
    ),
}


@dataclass(frozen=True, slots=True)
class RejectionRule:
    states: frozenset[TurnStatus | None] | None
    events: frozenset[TurnEvent] | None
    code: SchedulerErrorCode

    def matches(self, state: TurnStatus | None, event: TurnEvent) -> bool:
        if self.states is not None and state not in self.states:
            return False
        if self.events is not None and event not in self.events:
            return False
        return True


REJECTION_RULES: tuple[RejectionRule, ...] = (
    RejectionRule(
        frozenset({TurnStatus.DONE, TurnStatus.FAILED}),
        None,
        SchedulerErrorCode.TERMINAL_STATE,
    ),
    RejectionRule(
        frozenset({TurnStatus.DRAFT}),
        frozenset({TurnEvent.STEP_STARTED, TurnEvent.STEP_COMPLETED}),
        SchedulerErrorCode.PLAN_NOT_VALIDATED,
    ),
    RejectionRule(
        frozenset({TurnStatus.PENDING_GATE}),
        frozenset({TurnEvent.STEP_STARTED, TurnEvent.STEP_COMPLETED}),
        SchedulerErrorCode.GATE_NOT_RESOLVED,
    ),
    RejectionRule(None, None, SchedulerErrorCode.INVALID_TRANSITION),
)


def rejection_code(
    state: TurnStatus | None, event: TurnEvent
) -> SchedulerErrorCode:
    for rule in REJECTION_RULES:
        if rule.matches(state, event):
            return rule.code
    return SchedulerErrorCode.INVALID_TRANSITION


def normalize_event_type(raw: object) -> TurnEvent:
    if isinstance(raw, TurnEvent):
        return raw
    try:
        return TurnEvent(str(raw))
    except ValueError as exc:
        raise SchedulerError(
            SchedulerErrorCode.INVALID_TRANSITION, message="unknown event type"
        ) from exc


def lookup(
    state: TurnStatus | None, event: TurnEvent
) -> tuple[Transition, ...]:
    return TRANSITIONS.get((state, event), ())