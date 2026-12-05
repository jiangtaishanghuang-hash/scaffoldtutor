"""T6 计划生成器：全系统唯一的「模型 → 计划」入口。"""

from __future__ import annotations

import hashlib
import socket
import sqlite3
import time
import uuid
from collections.abc import Callable, Sequence
from dataclasses import dataclass

from pydantic import BaseModel, ConfigDict

from infra.db import get_connection
from models import TurnStatus
from plan.attempts import AttemptRecord, AttemptRecorder, JsonlAttemptRecorder
from plan.generation import (
    GENERATION_ERROR_MESSAGES,
    FailureSummary,
    GenerationErrorCode,
)
from plan.messages import DefaultMessageBuilder, MessageBuilder
from plan.model_client import (
    PLAN_MODEL_MAX_TOKENS,
    ChatMessage,
    ModelResponse,
    ModelUnavailable,
    OpenAICompatHttpClient,
    PlanModelClient,
)
from plan.output_parser import OutputParseError, derive_plan_id, parse_model_output
from plan.preview import PlanPreview, build_preview
from plan.schema import Dependency, Plan, PlanNode
from plan.validator import ValidatorConfigError, validate_plan
from scheduler.engine import apply_event
from scheduler.enums import SchedulerErrorCode, TurnEvent
from scheduler.errors import ApplyResult, SchedulerError

MODEL_CALL_TIMEOUT_S = 6.0
TASK_BUDGET_S = 14.0
MIN_RETRY_BUDGET_S = 1.5
MAX_ATTEMPTS = 2
MAX_GOAL_CHARS = 2000
PLAN_VERSION_INITIAL = 1


class GenerationRequest(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    turn_id: str
    student_id: str
    goal: str
    session_minutes: int = 15
    whitelist: frozenset[str] | None = None
    # 与 turns.require_plan_approval 同义：声明后计划需教师放行才进 READY。
    require_plan_approval: bool = False


@dataclass(frozen=True, slots=True)
class TurnSnapshot:
    turn_id: str
    status: str
    seq: int
    require_plan_approval: bool = False


@dataclass(frozen=True, slots=True)
class GenerationError:
    code: GenerationErrorCode
    message: str
    secondary_code: str | None = None
    location: str | None = None
    validated_plan_id: str | None = None


@dataclass(frozen=True, slots=True)
class GenerationOutcome:
    ok: bool
    task_id: str
    attempts_used: int
    plan: Plan | None
    preview: PlanPreview | None
    error: GenerationError | None
    event_applied: bool
    event_idempotent: bool
    turn_state: TurnStatus | None
    attempts_persisted: bool


_DIRECT_FAILURE_CODES = frozenset(
    {
        GenerationErrorCode.PLAN_OUTPUT_UNSTRUCTURED,
        GenerationErrorCode.PLAN_CONTRACT_VIOLATED,
        GenerationErrorCode.MODEL_TIMEOUT,
        GenerationErrorCode.MODEL_UNAVAILABLE,
    }
)


def _error(
    code: GenerationErrorCode,
    *,
    secondary_code: str | None = None,
    location: str | None = None,
    validated_plan_id: str | None = None,
) -> GenerationError:
    return GenerationError(
        code=code,
        message=GENERATION_ERROR_MESSAGES[code],
        secondary_code=secondary_code,
        location=location,
        validated_plan_id=validated_plan_id,
    )


def _failure(
    task_id: str,
    attempts_used: int,
    error: GenerationError,
    persisted: bool,
) -> GenerationOutcome:
    return GenerationOutcome(
        ok=False,
        task_id=task_id,
        attempts_used=attempts_used,
        plan=None,
        preview=None,
        error=error,
        event_applied=False,
        event_idempotent=False,
        turn_state=None,
        attempts_persisted=persisted,
    )


def _terminal_error(failure: FailureSummary) -> GenerationError:
    if failure.code in _DIRECT_FAILURE_CODES:
        return _error(
            failure.code,
            secondary_code=failure.secondary_code,
            location=failure.location,
        )
    return _error(
        GenerationErrorCode.GENERATION_FAILED,
        secondary_code=failure.secondary_code or failure.code.value,
        location=failure.location,
    )


def _normalize_whitelist(
    whitelist: frozenset[str] | None,
) -> frozenset[str] | None:
    if whitelist is None:
        return None
    normalized = {item.strip() for item in whitelist if item.strip()}
    return frozenset(normalized) or None


def _read_turn_snapshot(turn_id: str) -> TurnSnapshot | None:
    connection = get_connection()
    try:
        row = connection.execute(
            "SELECT turn_id, status, seq, require_plan_approval "
            "FROM turns WHERE turn_id = ?",
            (turn_id,),
        ).fetchone()
    finally:
        connection.close()

    if row is None:
        return None
    return TurnSnapshot(
        turn_id=row["turn_id"],
        status=row["status"],
        seq=int(row["seq"]),
        require_plan_approval=bool(row["require_plan_approval"]),
    )


def _run_guards(
    request: GenerationRequest,
    reader: Callable[[str], TurnSnapshot | None],
) -> tuple[TurnSnapshot | None, frozenset[str] | None, GenerationError | None]:
    if not request.turn_id.strip():
        return None, None, _error(GenerationErrorCode.GENERATION_REQUEST_INVALID)
    if not request.student_id.strip():
        return None, None, _error(GenerationErrorCode.GENERATION_REQUEST_INVALID)
    if not request.goal.strip() or len(request.goal) > MAX_GOAL_CHARS:
        return None, None, _error(GenerationErrorCode.GENERATION_REQUEST_INVALID)

    whitelist = _normalize_whitelist(request.whitelist)
    if whitelist is None:
        return None, None, _error(GenerationErrorCode.PLAN_WHITELIST_MISSING)

    try:
        snapshot = reader(request.turn_id)
    except sqlite3.Error:
        return None, whitelist, _error(GenerationErrorCode.STORAGE_UNAVAILABLE)

    if snapshot is None:
        return (
            None,
            whitelist,
            _error(
                GenerationErrorCode.GENERATION_STATE_NOT_ALLOWED,
                secondary_code="TURN_NOT_FOUND",
            ),
        )

    try:
        status = TurnStatus(snapshot.status)
    except ValueError:
        return (
            None,
            whitelist,
            _error(
                GenerationErrorCode.GENERATION_STATE_NOT_ALLOWED,
                secondary_code="STATUS_UNRECOGNIZED",
            ),
        )

    if status is not TurnStatus.DRAFT:
        return (
            None,
            whitelist,
            _error(
                GenerationErrorCode.GENERATION_STATE_NOT_ALLOWED,
                secondary_code="STATUS_NOT_DRAFT",
            ),
        )

    if snapshot.seq < 1:
        return (
            None,
            whitelist,
            _error(
                GenerationErrorCode.GENERATION_STATE_NOT_ALLOWED,
                secondary_code="TURN_SEQ_UNINITIALIZED",
            ),
        )

    return snapshot, whitelist, None


def _goal_fingerprint(goal: str) -> str:
    return hashlib.sha256(goal.encode("utf-8")).hexdigest()[:16]


def _build_record(
    task_id: str,
    request: GenerationRequest,
    attempt_no: int,
    model_id: str,
    duration_ms: int,
    plan: Plan | None,
    failure: FailureSummary | None,
    node_count: int | None,
    dependency_count: int | None,
    whitelist: frozenset[str],
) -> AttemptRecord:
    if plan is not None:
        return AttemptRecord(
            task_id=task_id,
            turn_id=request.turn_id,
            attempt_no=attempt_no,
            model_id=model_id,
            duration_ms=duration_ms,
            result="passed",
            plan_id=plan.plan_id,
            plan_version=PLAN_VERSION_INITIAL,
            goal_fingerprint=_goal_fingerprint(request.goal),
            goal_chars=len(request.goal),
            whitelist_size=len(whitelist),
            node_count=node_count,
            dependency_count=dependency_count,
        )

    assert failure is not None
    return AttemptRecord(
        task_id=task_id,
        turn_id=request.turn_id,
        attempt_no=attempt_no,
        model_id=model_id,
        duration_ms=duration_ms,
        result="failed",
        error_code=failure.code.value,
        secondary_code=failure.secondary_code,
        location=failure.location,
        goal_fingerprint=_goal_fingerprint(request.goal),
        goal_chars=len(request.goal),
        whitelist_size=len(whitelist),
        node_count=node_count,
        dependency_count=dependency_count,
    )


def _derive_event_id(plan_id: str) -> str:
    key = f"{plan_id}|{PLAN_VERSION_INITIAL}|{TurnEvent.PLAN_VALIDATED.value}"
    return "ev-" + uuid.uuid5(uuid.NAMESPACE_URL, key).hex


def _publish_plan(
    *,
    task_id: str,
    request: GenerationRequest,
    snapshot: TurnSnapshot,
    plan: Plan,
    submitter: Callable[..., ApplyResult],
    attempt_no: int,
    persisted: bool,
) -> GenerationOutcome:
    """把已验证的计划落成事件、推进回合状态。

    模型路径与「课程资料」路径共用这一段：两条路径唯一的差别是计划从哪
    来，落库与状态迁移必须完全一致，否则回放会看到两种不同的历史。
    """
    preview = build_preview(plan, attempt_no)
    event_id = _derive_event_id(plan.plan_id)
    payload = {
        "plan_id": plan.plan_id,
        "plan_version": PLAN_VERSION_INITIAL,
        # 计划内容与事件同批落库：计划版本材料化成执行图（steps）时
        # 只认这份内容，不再回头调用模型。
        "nodes": [node.model_dump() for node in plan.nodes],
        "dependencies": [
            dependency.model_dump() for dependency in plan.dependencies
        ],
        "require_plan_approval": bool(
            request.require_plan_approval or snapshot.require_plan_approval
        ),
    }
    try:
        applied = submitter(
            request.turn_id,
            TurnEvent.PLAN_VALIDATED,
            payload,
            expected_seq=snapshot.seq,
            event_id=event_id,
        )
    except SchedulerError as exc:
        if exc.code in (
            SchedulerErrorCode.STORAGE_UNAVAILABLE,
            SchedulerErrorCode.STATE_INCONSISTENT,
        ):
            error = _error(
                GenerationErrorCode.STORAGE_UNAVAILABLE,
                secondary_code=exc.code.value,
            )
        else:
            error = _error(
                GenerationErrorCode.PLAN_EVENT_REJECTED,
                secondary_code=exc.code.value,
                validated_plan_id=plan.plan_id,
            )
        return GenerationOutcome(
            ok=False,
            task_id=task_id,
            attempts_used=attempt_no,
            plan=None,
            preview=preview,
            error=error,
            event_applied=False,
            event_idempotent=False,
            turn_state=None,
            attempts_persisted=persisted,
        )

    return GenerationOutcome(
        ok=True,
        task_id=task_id,
        attempts_used=attempt_no,
        plan=plan,
        preview=preview,
        error=None,
        event_applied=True,
        event_idempotent=not applied.applied,
        turn_state=applied.state,
        attempts_persisted=persisted,
    )


MATERIALS_MAX_NODES = 12


def build_plan_from_materials(
    *,
    turn_id: str,
    goal: str,
    materials: Sequence[tuple[str, str]],
    whitelist: frozenset[str],
) -> Plan:
    """按教师/学生贴进来的资料顺序生成线性计划。

    「资料 → 计划」不调用模型：节点就是资料里的知识点，依赖按粘贴顺序串
    成链。这样演示不依赖模型密钥，而校验、版本、门禁、执行图全部照旧；
    一旦配置了模型，路由会优先走模型路径，这份线性计划只作为降级出口。
    """
    nodes = [
        PlanNode(node_id=f"n{index}", node_ref=ref, title=title)
        for index, (ref, title) in enumerate(materials, start=1)
    ]
    dependencies = [
        Dependency(from_node=f"n{index}", to_node=f"n{index + 1}")
        for index in range(1, len(nodes))
    ]
    return Plan(
        plan_id=derive_plan_id(turn_id, goal, whitelist, PLAN_VERSION_INITIAL),
        nodes=nodes,
        dependencies=dependencies,
    )


def generate_plan_from_materials(
    request: GenerationRequest,
    materials: Sequence[tuple[str, str]],
    *,
    turn_reader: Callable[[str], TurnSnapshot | None] | None = None,
    event_submitter: Callable[..., ApplyResult] | None = None,
) -> GenerationOutcome:
    """不调用模型的计划生成：用于资料模式与模型不可用时的降级。"""
    task_id = str(uuid.uuid4())
    reader = turn_reader if turn_reader is not None else _read_turn_snapshot
    submitter = event_submitter if event_submitter is not None else apply_event

    snapshot, whitelist, guard_error = _run_guards(request, reader)
    if guard_error is not None:
        return _failure(task_id, 0, guard_error, True)

    assert snapshot is not None and whitelist is not None

    plan = build_plan_from_materials(
        turn_id=request.turn_id,
        goal=request.goal,
        materials=materials,
        whitelist=whitelist,
    )
    try:
        validation = validate_plan(plan.model_dump(), set(whitelist))
    except ValidatorConfigError:
        return _failure(
            task_id,
            1,
            _error(GenerationErrorCode.PLAN_WHITELIST_MISSING),
            True,
        )

    if not validation.ok or validation.plan is None:
        validation_error = validation.error
        return _failure(
            task_id,
            1,
            _error(
                GenerationErrorCode.PLAN_INVALID,
                secondary_code=validation_error.code.value
                if validation_error is not None
                else None,
                location=validation_error.location
                if validation_error is not None
                else None,
            ),
            True,
        )

    return _publish_plan(
        task_id=task_id,
        request=request,
        snapshot=snapshot,
        plan=validation.plan,
        submitter=submitter,
        attempt_no=1,
        persisted=True,
    )

def generate_plan(
    request: GenerationRequest,
    *,
    model_client: PlanModelClient | None = None,
    message_builder: MessageBuilder | None = None,
    turn_reader: Callable[[str], TurnSnapshot | None] | None = None,
    event_submitter: Callable[..., ApplyResult] | None = None,
    recorder: AttemptRecorder | None = None,
) -> GenerationOutcome:
    task_id = str(uuid.uuid4())
    client = model_client if model_client is not None else OpenAICompatHttpClient()
    builder = message_builder if message_builder is not None else DefaultMessageBuilder()
    reader = turn_reader if turn_reader is not None else _read_turn_snapshot
    submitter = event_submitter if event_submitter is not None else apply_event
    attempt_log = recorder if recorder is not None else JsonlAttemptRecorder()
    persisted = True

    snapshot, whitelist, guard_error = _run_guards(request, reader)
    if guard_error is not None:
        return _failure(task_id, 0, guard_error, persisted)

    assert snapshot is not None and whitelist is not None

    deadline = time.monotonic() + TASK_BUDGET_S
    attempt_no = 1
    attempts_used = 0
    last_failure: FailureSummary | None = None

    while True:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            fallback = last_failure or FailureSummary(
                GenerationErrorCode.GENERATION_FAILED,
                None,
                None,
                "task budget exhausted",
            )
            return _failure(
                task_id,
                attempts_used,
                _terminal_error(fallback),
                persisted,
            )

        messages = builder.build(
            goal=request.goal,
            session_minutes=request.session_minutes,
            whitelist=whitelist,
            attempt_no=attempt_no,
            previous_failure=last_failure,
        )
        timeout_s = min(MODEL_CALL_TIMEOUT_S, max(remaining, 0.0))
        started = time.monotonic()

        plan: Plan | None = None
        failure: FailureSummary | None = None
        model_id = "unset"
        node_count: int | None = None
        dependency_count: int | None = None
        validator_config_error = False

        try:
            response = client.complete(messages, timeout_s=timeout_s)
        except (TimeoutError, socket.timeout):
            failure = FailureSummary(
                GenerationErrorCode.MODEL_TIMEOUT,
                None,
                None,
                "model call timed out",
            )
        except ModelUnavailable as exc:
            failure = FailureSummary(
                GenerationErrorCode.MODEL_UNAVAILABLE,
                None,
                None,
                str(exc),
            )
        else:
            model_id = response.model_id or "unset"
            parsed = None
            try:
                parsed = parse_model_output(
                    response.text,
                    response.finish_reason,
                )
            except OutputParseError as exc:
                failure = FailureSummary(
                    GenerationErrorCode(exc.category),
                    exc.reason.value,
                    exc.location,
                    exc.detail,
                )

            if parsed is not None:
                candidate = Plan(
                    plan_id=derive_plan_id(
                        request.turn_id,
                        request.goal,
                        whitelist,
                        PLAN_VERSION_INITIAL,
                    ),
                    nodes=parsed.draft.nodes,
                    dependencies=parsed.draft.dependencies,
                )
                try:
                    validation = validate_plan(
                        candidate.model_dump(),
                        set(whitelist),
                    )
                except ValidatorConfigError:
                    validator_config_error = True
                    failure = FailureSummary(
                        GenerationErrorCode.PLAN_WHITELIST_MISSING,
                        "VALIDATOR_CONFIG_MISSING",
                        None,
                        "validator configuration missing",
                    )
                else:
                    if validation.ok and validation.plan is not None:
                        plan = validation.plan
                        node_count = len(plan.nodes)
                        dependency_count = len(plan.dependencies)
                    else:
                        validation_error = validation.error
                        failure = FailureSummary(
                            GenerationErrorCode.PLAN_INVALID,
                            validation_error.code.value
                            if validation_error is not None
                            else None,
                            validation_error.location
                            if validation_error is not None
                            else None,
                            "plan failed validation",
                        )

        duration_ms = int((time.monotonic() - started) * 1000)
        record = _build_record(
            task_id,
            request,
            attempt_no,
            model_id,
            duration_ms,
            plan,
            failure,
            node_count,
            dependency_count,
            whitelist,
        )
        persisted = attempt_log.record(record) and persisted
        attempts_used = attempt_no

        if plan is not None:
            return _publish_plan(
                task_id=task_id,
                request=request,
                snapshot=snapshot,
                plan=plan,
                submitter=submitter,
                attempt_no=attempt_no,
                persisted=persisted,
            )

        assert failure is not None

        if validator_config_error:
            return _failure(
                task_id,
                attempt_no,
                _error(
                    GenerationErrorCode.PLAN_WHITELIST_MISSING,
                    secondary_code=failure.secondary_code,
                ),
                persisted,
            )

        if attempt_no >= MAX_ATTEMPTS:
            return _failure(
                task_id,
                attempt_no,
                _terminal_error(failure),
                persisted,
            )

        if deadline - time.monotonic() < MIN_RETRY_BUDGET_S:
            return _failure(
                task_id,
                attempt_no,
                _terminal_error(failure),
                persisted,
            )

        last_failure = failure
        attempt_no += 1


__all__ = [
    "ChatMessage",
    "DefaultMessageBuilder",
    "FailureSummary",
    "GenerationError",
    "GenerationErrorCode",
    "GenerationOutcome",
    "GenerationRequest",
    "MessageBuilder",
    "ModelResponse",
    "ModelUnavailable",
    "OpenAICompatHttpClient",
    "PLAN_MODEL_MAX_TOKENS",
    "PlanModelClient",
    "TurnSnapshot",
    "build_plan_from_materials",
    "generate_plan",
    "generate_plan_from_materials",
]
