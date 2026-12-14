from __future__ import annotations

from enum import StrEnum


class TurnEvent(StrEnum):
    TURN_CREATED = "TURN_CREATED"
    PLAN_VALIDATED = "PLAN_VALIDATED"
    STEP_STARTED = "STEP_STARTED"
    STEP_COMPLETED = "STEP_COMPLETED"
    GATE_RESOLVED = "GATE_RESOLVED"
    TURN_FAILED = "TURN_FAILED"
    STEP_CREATED = "STEP_CREATED"
    GATE_CREATED = "GATE_CREATED"
    HINT_SHOWN = "HINT_SHOWN"
    GATE_REJECTED = "GATE_REJECTED"
    # 教师驳回计划级门禁：与步骤闸门驳回不同，它会退回 DRAFT 让学生重生成。
    PLAN_GATE_REJECTED = "PLAN_GATE_REJECTED"
    STEP_FAILED = "STEP_FAILED"
    EVALUATION_INVALIDATED = "EVALUATION_INVALIDATED"
    # 提示被安全闸拦下：留痕用于计算泄露率（hint_rejected / 总提示）。
    HINT_REJECTED = "HINT_REJECTED"
    # 学生提交物入库：把"学生自己写的东西"变成可编号的证据，
    # 批改时才能引用它，而不是只引用系统事件。
    WORK_SUBMITTED = "WORK_SUBMITTED"
    # 前测/自评：记录"起点声明"，是路径调整的事实基础，不推进回合。
    ASSESSMENT = "ASSESSMENT"
    # 路径调整被教师批准：调整本身单独存表，事件只留审计引用，
    # 这样回放能看到"教师批准过这次调整"，但不会把计划版本也改掉。
    PATH_ADJUSTED = "PATH_ADJUSTED"


NON_TRANSITION_EVENTS: frozenset[TurnEvent] = frozenset(
    {
        TurnEvent.STEP_CREATED,
        TurnEvent.GATE_CREATED,
        TurnEvent.HINT_SHOWN,
        TurnEvent.GATE_REJECTED,
        # 步骤失败是"业务事实"而不是状态迁移：记录一次判定未通过，
        # 但回合仍停留在当前步骤，由教学流程决定后续动作。
        TurnEvent.STEP_FAILED,
        # 熔断是"审计事实"而不是状态迁移：它必须落事件可统计，
        # 但不能把回合推进到别的状态（否则伪造引用能让回合卡死）。
        TurnEvent.EVALUATION_INVALIDATED,
        # 拦下提示同样是"审计事实"：不改回合状态，只证明安全闸生效。
        TurnEvent.HINT_REJECTED,
        # 提交物是"学生留下的事实"，不是推进：回合状态仍由步骤推进决定。
        TurnEvent.WORK_SUBMITTED,
        # 前测同理：它改变的是"系统对起点的判断"，不是回合状态。
        TurnEvent.ASSESSMENT,
        # 路径调整是教师决策的审计事实，调整内容存在 path_adjustments 里。
        TurnEvent.PATH_ADJUSTED,
    }
)


class StepStatus(StrEnum):
    PENDING = "PENDING"
    RUNNING = "RUNNING"
    DONE = "DONE"


class StepsEffect(StrEnum):
    NONE = "NONE"
    START_STEP = "START_STEP"
    COMPLETE_CURRENT = "COMPLETE_CURRENT"
    COMPLETE_AND_START_NEXT = "COMPLETE_AND_START_NEXT"
    # 计划级人工门禁放行：标记 gate、应用待生效版本并材料化执行图。
    PLAN_APPROVAL = "PLAN_APPROVAL"


class GuardId(StrEnum):
    G_TURN_ABSENT = "G_TURN_ABSENT"
    G_PLAN_VALIDATED = "G_PLAN_VALIDATED"
    G_HAS_PENDING_STEP = "G_HAS_PENDING_STEP"
    G_NO_NEXT_STEP = "G_NO_NEXT_STEP"
    G_NEXT_STEP_IS_GATE = "G_NEXT_STEP_IS_GATE"
    G_NEXT_STEP_EXISTS = "G_NEXT_STEP_EXISTS"
    G_GATE_SUBMITTED_WITH_NEXT = "G_GATE_SUBMITTED_WITH_NEXT"
    G_GATE_SUBMITTED_NO_NEXT = "G_GATE_SUBMITTED_NO_NEXT"
    # 计划级门禁：生成时要求教师确认 / 教师已放行。
    G_PLAN_APPROVAL_REQUIRED = "G_PLAN_APPROVAL_REQUIRED"
    G_PLAN_APPROVAL_GRANTED = "G_PLAN_APPROVAL_GRANTED"
    G_ALWAYS = "G_ALWAYS"


class TransitionCode(StrEnum):
    TR_01 = "TR-01"
    TR_02 = "TR-02"
    TR_03 = "TR-03"
    TR_04 = "TR-04"
    TR_05 = "TR-05"
    TR_06 = "TR-06"
    TR_07 = "TR-07"
    TR_08 = "TR-08"
    TR_09 = "TR-09"
    TR_10 = "TR-10"
    TR_11 = "TR-11"
    TR_12 = "TR-12"
    TR_13 = "TR-13"
    TR_14 = "TR-14"
    TR_15 = "TR-15"


class SchedulerErrorCode(StrEnum):
    INVALID_TRANSITION = "INVALID_TRANSITION"
    GUARD_FAILED = "GUARD_FAILED"
    PLAN_NOT_VALIDATED = "PLAN_NOT_VALIDATED"
    GATE_NOT_RESOLVED = "GATE_NOT_RESOLVED"
    TERMINAL_STATE = "TERMINAL_STATE"
    SEQ_CONFLICT = "SEQ_CONFLICT"
    STORAGE_UNAVAILABLE = "STORAGE_UNAVAILABLE"
    STATE_INCONSISTENT = "STATE_INCONSISTENT"
    REPLAY_TARGET_INVALID = "REPLAY_TARGET_INVALID"
    REPLAY_TARGET_UNREACHABLE = "REPLAY_TARGET_UNREACHABLE"


class GuardMode(StrEnum):
    ONLINE = "ONLINE"
    REPLAY = "REPLAY"

class DivergenceReason(StrEnum):
    EVENT_EMPTY = "event_empty"
    SEQ_GAP = "seq_gap"
    PAYLOAD_INVALID = "payload_invalid"
    GUARD_UNSATISFIED = "guard_unsatisfied"
    FINAL_STATE_MISMATCH = "final_state_mismatch"