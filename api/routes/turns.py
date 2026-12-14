from __future__ import annotations

import asyncio
import json
import logging
import os
import sqlite3
import time
from collections.abc import AsyncIterator, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Header, Path as PathParam, Query, Response
from fastapi.responses import JSONResponse, StreamingResponse
from starlette.concurrency import run_in_threadpool

from api.auth.audit import log_auth_event
from api.auth.dependencies import get_principal, require_student, require_teacher
from api.auth.models import Principal, Role
from api.auth.scope import turn_scope
from api.db import get_connection
from api.errors import ApiError, error_body
from api.preferences_service import get_preferences
from mastery import service as mastery_service
from api.mock_stream import CHUNK_INTERVAL_MS, build_chunks
from api.schemas import (
    CurrentPlanBody,
    CurrentPlanResponse,
    PlanApproveResponse,
    PlanGenerateRequest,
    PlanGenerateResponse,
    PlanRejectRequest,
    PlanRejectResponse,
    StepProgressResponse,
    TeacherTurnItem,
    TutorChatRequest,
    TutorChatResponse,
    TurnAdviceResponse,
    TeacherTurnListResponse,
    TurnCreateRequest,
    TurnDetailEvents,
    TurnDetailGate,
    TurnDetailResponse,
    TurnDetailTurn,
    TurnEventItem,
    TurnEventListResponse,
    TurnReplayEntry,
    TurnReplayResponse,
    TurnResponse,
)
from api.sse_codec import encode_chunk, encode_done, encode_error, encode_meta
from agents.schemas import resolve as resolve_schema
from api.advice import AdviceError, generate_advice
from api.tutor import TutorError, ask_tutor
from infra.model_http import ModelResponse, OpenAICompatHttpClient
from lightweight.cache import ResultCache
from lightweight.config import LightweightConfig, load_config, negative_cache_settings
from lightweight.errors import LightweightError
from lightweight.negative_cache import NegativeCache, NegativeCacheConfig
from lightweight.routing import Router, RoutingConfig
from lightweight.runtime import LightweightRuntime, RuntimeResult
from lightweight.scope import build_scope
from lightweight.stages import ensure_catalog_usable, load_stages
from lightweight.stream import (
    MAX_CHUNK_CHARS,
    STREAM_TIMEOUT_SECONDS,
    LightweightStreamService,
    frames_for,
    timeout_frame,
)
from models import TurnStatus
from plan.generation import GENERATION_ERROR_MESSAGES, GenerationErrorCode
from plan.generator import (
    GenerationError,
    GenerationRequest,
    generate_plan,
    generate_plan_from_materials,
)
from plan_version import service
from plan_version import store as plan_version_store
from plan_version.content import WHITELIST_ENV
from plan_version.enums import ContentState, PlanVersionSource, PlanVersionStatus
from plan_version.errors import PlanVersionError, PlanVersionErrorCode, TurnAbsentError
from scheduler.engine import create_turn as create_turn_in_state_machine
from scheduler.engine import apply_event
from scheduler.enums import SchedulerErrorCode, StepStatus, TurnEvent
from scheduler.errors import REASON_MESSAGES, SchedulerError
from scheduler.replay import ReplayWindow, replay_turn_at
from scheduler.replay import TurnReplayEntry as ReplayEntryDomain

router = APIRouter(prefix="/api/turns", tags=["turns"])

logger = logging.getLogger(__name__)


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


MAX_IDEMPOTENCY_KEY_LENGTH = 128
MAX_REJECT_REASON_LENGTH = 500

# 计划生成错误码 → HTTP 状态：一码一状态，禁止同一错误码映射到多个状态。
_GENERATION_ERROR_STATUS: dict[GenerationErrorCode, int] = {
    GenerationErrorCode.GENERATION_REQUEST_INVALID: 422,
    GenerationErrorCode.PLAN_WHITELIST_MISSING: 422,
    GenerationErrorCode.PLAN_OUTPUT_UNSTRUCTURED: 422,
    GenerationErrorCode.PLAN_CONTRACT_VIOLATED: 422,
    GenerationErrorCode.PLAN_INVALID: 422,
    GenerationErrorCode.GENERATION_STATE_NOT_ALLOWED: 409,
    GenerationErrorCode.MODEL_TIMEOUT: 504,
    GenerationErrorCode.MODEL_UNAVAILABLE: 502,
    GenerationErrorCode.GENERATION_FAILED: 500,
    GenerationErrorCode.PLAN_EVENT_REJECTED: 500,
    GenerationErrorCode.STORAGE_UNAVAILABLE: 503,
}

# 驳回只允许在闸门待确认时发生；其余状态一律拒绝，且不写任何版本。
_REJECT_ALLOWED_STATUS = TurnStatus.PENDING_GATE

# 驳回记录只留原因，不带内容快照：重新生成会产出新计划，旧内容没有比对价值。
_REJECT_PLAN_CONTENT = json.dumps(
    {"plan_id": None, "nodes": [], "dependencies": []}, ensure_ascii=False
)


def _get_model_client() -> OpenAICompatHttpClient:
    """模型客户端唯一注入点；测试通过替换本函数注入替身，禁止真实网络调用。"""
    return OpenAICompatHttpClient()


def _get_tutor_client() -> OpenAICompatHttpClient:
    """学习助手模型客户端注入点；与计划模型共用同一传输实现。"""
    return OpenAICompatHttpClient()


def _get_advice_client() -> OpenAICompatHttpClient:
    """学习建议模型客户端注入点；测试可替换，禁止真实网络调用。"""
    return OpenAICompatHttpClient()


@contextmanager
def _immediate_txn(conn: sqlite3.Connection) -> Iterator[None]:
    """复刻版本服务的写事务边界：显式 BEGIN IMMEDIATE，异常必回滚。"""
    owns = not conn.in_transaction
    if owns:
        conn.execute("BEGIN IMMEDIATE")
    try:
        yield
        if owns:
            conn.execute("COMMIT")
    except BaseException:
        if owns and conn.in_transaction:
            conn.execute("ROLLBACK")
        raise


def _generation_whitelist(provided: list[str] | None) -> frozenset[str] | None:
    """请求没给白名单时退回课程配置（PLAN_NODE_WHITELIST，逗号分隔）。

    白名单是"允许被引用的知识点"清单，属于课程配置而不是学生的自由输入；
    两边都没有就保持 422 PLAN_WHITELIST_MISSING，由前端给出配置指引，
    而不是让模型先产出再被校验器拦掉（那样白烧一次调用）。
    """
    if provided:
        return frozenset(provided)
    configured = os.environ.get(WHITELIST_ENV, "")
    items = frozenset(
        item.strip() for item in configured.split(",") if item.strip()
    )
    return items or None


def _map_generation_error(error: GenerationError) -> ApiError:
    # 只透出稳定错误码与文案；secondary_code / 异常栈 / SQL 均不进响应体。
    return ApiError(
        _GENERATION_ERROR_STATUS.get(error.code, 500),
        error.code.value,
        error.message,
    )


@router.post("", response_model=TurnResponse, status_code=201)
def create_turn(
    payload: TurnCreateRequest,
    principal: Annotated[Principal, Depends(require_student)],
    response: Response,
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
) -> TurnResponse:
    # require_student 对匿名抛 401、对教师抛 403，principal 恒非 None；
    # 这里不再保留 "无认证" 回退分支——那类分支一旦有人把依赖换成可选版
    # 就会立刻变成水平越权（见 tech_debt #19）。
    if payload.student_id != principal.user_id:
        log_auth_event(
            "identity",
            "deny",
            user=principal.user_id,
            reason="identity_mismatch",
        )
        raise ApiError(
            422,
            "VALIDATION_ERROR",
            "student_id: does not match authenticated user",
        )
    student_id = principal.user_id

    # 幂等键缺失、空白或超长都视为无效，退回旧路径正常新建，不报 400。
    key = (idempotency_key or "").strip()
    if not key or len(key) > MAX_IDEMPOTENCY_KEY_LENGTH:
        key = None

    # 重放读回分两处：这里路由层快路径先查既有回合（常见重放完全不写库），
    # engine 内唯一索引再兜底并发插入。两处都只读，都不会产生 TURN_CREATED。
    if key is not None:
        try:
            conn = get_connection()
            try:
                existing = conn.execute(
                    "SELECT turn_id, topic, status FROM turns "
                    "WHERE student_id = ? AND client_request_id = ?",
                    (student_id, key),
                ).fetchone()
            finally:
                conn.close()
        except sqlite3.Error as exc:
            raise ApiError(
                503, "STORAGE_UNAVAILABLE", "storage read failed"
            ) from exc

        if existing is not None:
            # 重放：显式告诉调用方"这是旧回合"，与契约 api-contract.yaml 一致
            # （首建不带该头）。前端据此可避免把重复提交当成新任务。
            response.headers["Idempotent-Replay"] = "true"
            return TurnResponse(
                turn_id=existing["turn_id"],
                student_id=student_id,
                topic=existing["topic"],
                status=existing["status"],
            )

    # 建回合统一走状态机：写 turns + TURN_CREATED 事件、seq=1，保证
    # "状态与事件同事务"（铁律 12）；路由层不再自己 INSERT。
    try:
        applied = create_turn_in_state_machine(
            student_id,
            payload.topic,
            client_request_id=key,
            require_plan_approval=payload.require_plan_approval,
        )
    except SchedulerError as exc:
        raise ApiError(503, "STORAGE_UNAVAILABLE", "storage write failed") from exc
    except sqlite3.Error as exc:
        raise ApiError(503, "STORAGE_UNAVAILABLE", "storage write failed") from exc

    # engine 的唯一索引兜底：并发同时插入时只有一个真正 applied，
    # 另一个读回既有回合并返回 applied=False，同样是重放。
    if not applied.applied:
        response.headers["Idempotent-Replay"] = "true"

    return TurnResponse(
        turn_id=applied.turn_id,
        student_id=student_id,
        topic=payload.topic,
        status=applied.state,
    )

@router.get("", response_model=TeacherTurnListResponse)
def list_turns(
    student_id: Annotated[str | None, Query(max_length=64)] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    principal: Principal = Depends(require_teacher),
) -> TeacherTurnListResponse:
    clause = turn_scope(principal)
    try:
        conn = get_connection()
        try:
            rows = service.list_teacher_turns(
                conn,
                scope_sql=clause.sql_fragment,
                scope_params=clause.params,
                student_id=student_id,
                limit=limit,
            )
        finally:
            conn.close()
    except sqlite3.Error as exc:
        raise ApiError(503, "STORAGE_UNAVAILABLE", "storage read failed") from exc

    return TeacherTurnListResponse(
        turns=[TeacherTurnItem.model_validate(row) for row in rows]
    )


def _fetch_turn_row(turn_id: str, principal: Principal) -> sqlite3.Row | None:
    clause = turn_scope(principal)
    sql = (
        "SELECT t.turn_id, t.student_id, t.topic, t.status, t.seq "
        "FROM turns t WHERE t.turn_id = ?"
        f" AND {clause.sql_fragment}"
    )
    params: list[str] = [turn_id, *clause.params]

    try:
        conn = get_connection()
        try:
            return conn.execute(sql, tuple(params)).fetchone()
        finally:
            conn.close()
    except sqlite3.Error as exc:
        raise ApiError(503, "STORAGE_UNAVAILABLE", "storage read failed") from exc


def _log_turn_miss(turn_id: str, principal: Principal) -> None:
    exists = False

    try:
        conn = get_connection()
        try:
            row = conn.execute(
                "SELECT 1 FROM turns WHERE turn_id = ?", (turn_id,)
            ).fetchone()
            exists = row is not None
        finally:
            conn.close()
    except sqlite3.Error:
        exists = False
    log_auth_event(
        "scope",
        "deny" if exists else "miss",
        user=principal.user_id,
        reason="scope_denied" if exists else "not_found",
        target=turn_id,
    )


def _require_turn_status(raw: object, turn_id: str) -> TurnStatus:
    """解析回合状态；记录值非法时给出专属错误码而不是 500。"""
    try:
        return TurnStatus(str(raw))
    except ValueError as exc:
        raise ApiError(
            422,
            "REPLAY_TARGET_INVALID",
            f"回合状态记录异常（{turn_id}），无法回放",
        ) from exc


def _parse_plan_version(row: sqlite3.Row | None) -> int | None:
    if row is None:
        return None
    try:
        payload = json.loads(row["payload"])
    except (TypeError, json.JSONDecodeError):
        return None
    if not isinstance(payload, dict):
        return None
    version = payload.get("plan_version")
    if isinstance(version, bool) or not isinstance(version, int):
        return None
    return version


def _resolve_plan_version(
    row_value: object, latest_plan_row: sqlite3.Row | None
) -> int | None:
    if (
        isinstance(row_value, int)
        and not isinstance(row_value, bool)
        and row_value > 0
    ):
        return row_value
    return _parse_plan_version(latest_plan_row)


def _decode_payload(raw: str) -> dict[str, object]:
    try:
        payload = json.loads(raw)
    except (TypeError, json.JSONDecodeError):
        return {}
    return payload if isinstance(payload, dict) else {}


@dataclass(frozen=True, slots=True)
class _TurnDetail:
    """回合详情读模型：字段显式，避免 dict[str, object] 带来的类型忽略。"""

    turn_id: str
    student_id: str
    status: TurnStatus
    created_at: str
    plan_version: int | None
    event_count: int
    last_seq: int
    gate_status: str | None
    steps: list[dict[str, object]]


def _plan_node_titles(payload: object) -> dict[str, list[str]]:
    """PLAN_VALIDATED 里的 node_ref -> 按节点顺序排列的标题队列。

    同一知识点可以有多个步骤（复习/检查点会复制 node_ref），不能再用
    ``dict[ref] = title`` 把前面的标题覆盖掉。只用于展示，不参与状态。
    """
    if isinstance(payload, str):
        payload = _decode_payload(payload)
    if not isinstance(payload, dict):
        return {}
    nodes = payload.get("nodes")
    if not isinstance(nodes, list):
        return {}
    titles: dict[str, list[str]] = {}
    for node in nodes:
        if not isinstance(node, dict):
            continue
        ref = str(node.get("node_ref") or "").strip()
        title = str(node.get("title") or "").strip()
        if ref:
            titles.setdefault(ref, []).append(title)
    return titles


def _read_turn_detail(turn_id: str, principal: Principal) -> _TurnDetail | None:
    clause = turn_scope(principal)
    sql = (
        "SELECT t.turn_id, t.student_id, t.status, t.created_at, t.plan_version "
        "FROM turns t WHERE t.turn_id = ?"
        f" AND {clause.sql_fragment}"
    )
    params: list[str] = [turn_id, *clause.params]

    try:
        conn = get_connection()
        try:
            row = conn.execute(sql, tuple(params)).fetchone()
            if row is None:
                return None
            counts = conn.execute(
                "SELECT COUNT(*) AS total, COALESCE(MAX(seq), 0) AS last_seq "
                "FROM events WHERE turn_id = ?",
                (turn_id,),
            ).fetchone()
            latest_plan = conn.execute(
                "SELECT payload FROM events WHERE turn_id = ? AND type = ? "
                "ORDER BY seq DESC LIMIT 1",
                (turn_id, "PLAN_VALIDATED"),
            ).fetchone()
            gate = conn.execute(
                "SELECT state FROM gates WHERE turn_id = ? ORDER BY rowid DESC LIMIT 1",
                (turn_id,),
            ).fetchone()
            step_rows = conn.execute(
                "SELECT step_id, node_ref, status, order_no, created_at "
                "FROM steps WHERE turn_id = ? ORDER BY order_no ASC",
                (turn_id,),
            ).fetchall()
            node_titles = {
                ref: list(titles)
                for ref, titles in _plan_node_titles(
                    latest_plan["payload"] if latest_plan is not None else None
                ).items()
            }
            step_views: list[dict[str, object]] = []
            for step in step_rows:
                ref = str(step["node_ref"])
                candidates = node_titles.get(ref, [])
                title = candidates.pop(0) if candidates else ""
                step_views.append(
                    {
                        "step_id": str(step["step_id"]),
                        "node_ref": ref,
                        "node_title": title,
                        "status": str(step["status"]),
                        "order_no": int(step["order_no"]),
                        "created_at": str(step["created_at"]),
                    }
                )
            return _TurnDetail(
                turn_id=str(row["turn_id"]),
                student_id=str(row["student_id"]),
                status=_require_turn_status(row["status"], turn_id),
                created_at=str(row["created_at"]),
                plan_version=_resolve_plan_version(
                    row["plan_version"], latest_plan
                ),
                event_count=int(counts["total"]),
                last_seq=int(counts["last_seq"]),
                gate_status=None if gate is None else str(gate["state"]),
                steps=step_views,
            )
        finally:
            conn.close()
    except sqlite3.Error as exc:
        raise ApiError(503, "STORAGE_UNAVAILABLE", "storage read failed") from exc


def _require_turn_status(raw: object, turn_id: str) -> TurnStatus:
    try:
        return TurnStatus(str(raw))
    except ValueError as exc:
        raise ApiError(
            500,
            "STATE_INCONSISTENT",
            f"turn {turn_id} has an unrecognized status",
        ) from exc


@router.get("/{turn_id}", response_model=TurnDetailResponse)
def get_turn(
    turn_id: str,
    principal: Annotated[Principal, Depends(get_principal)],
) -> TurnDetailResponse:
    detail = _read_turn_detail(turn_id, principal)

    if detail is None:
        _log_turn_miss(turn_id, principal)
        raise ApiError(404, "TURN_NOT_FOUND", "turn not found")

    return TurnDetailResponse(
        turn=TurnDetailTurn(
            id=detail.turn_id,
            student_id=detail.student_id,
            plan_version=detail.plan_version,
            status=detail.status,
            created_at=detail.created_at,
        ),
        steps=detail.steps,
        events=TurnDetailEvents(
            count=detail.event_count,
            last_seq=detail.last_seq,
        ),
        gate=(
            None
            if detail.gate_status is None
            else TurnDetailGate(status=detail.gate_status)
        ),
    )


@router.get("/{turn_id}/plan", response_model=CurrentPlanResponse)
def get_current_plan(
    turn_id: str,
    principal: Annotated[Principal, Depends(get_principal)],
    plan_version: Annotated[int | None, Query(ge=1)] = None,
) -> CurrentPlanResponse | JSONResponse:
    clause = turn_scope(principal)
    try:
        conn = get_connection()
        try:
            if (
                service.load_scoped_turn(
                    conn, turn_id, clause.sql_fragment, clause.params
                )
                is None
            ):
                _log_turn_miss(turn_id, principal)
                raise ApiError(404, "TURN_NOT_FOUND", "turn not found")
            data = service.get_current_plan(conn, turn_id, plan_version)
        finally:
            conn.close()
    except TurnAbsentError:
        _log_turn_miss(turn_id, principal)
        raise ApiError(404, "TURN_NOT_FOUND", "turn not found") from None
    except PlanVersionError as exc:
        if exc.code is PlanVersionErrorCode.PLAN_VERSION_CONFLICT:
            # 冲突详情放进 error 对象内部：全局错误体只有 {error:{...}} 一个形状，
            # 平铺到顶层会让前端 normalizeError 之外还要记一种特例。
            body = error_body(exc.code.value, exc.message)
            body["error"]["current_plan_version"] = exc.current_plan_version
            return JSONResponse(status_code=exc.http_status, content=body)
        raise ApiError(exc.http_status, exc.code.value, exc.message) from exc
    except sqlite3.Error as exc:
        raise ApiError(503, "STORAGE_UNAVAILABLE", "storage read failed") from exc

    return CurrentPlanResponse.model_validate(data)


@router.post(
    "/{turn_id}/plan/generate",
    response_model=PlanGenerateResponse,
    status_code=201,
)
def generate_turn_plan(
    turn_id: str,
    payload: PlanGenerateRequest,
    principal: Annotated[Principal, Depends(require_student)],
) -> PlanGenerateResponse:
    clause = turn_scope(principal)
    try:
        conn = get_connection()
        try:
            turn_row = service.load_scoped_turn(
                conn, turn_id, clause.sql_fragment, clause.params
            )
            preferences = get_preferences(conn, principal.user_id)
        finally:
            conn.close()
    except sqlite3.Error as exc:
        raise ApiError(503, "STORAGE_UNAVAILABLE", "storage read failed") from exc

    # 不存在与越权走同一分支，响应逐字段一致（存在性双盲）。
    if turn_row is None:
        _log_turn_miss(turn_id, principal)
        raise ApiError(404, "TURN_NOT_FOUND", "turn not found")

    materials = [
        (item.node_ref.strip(), item.title.strip())
        for item in (payload.materials or [])
    ]
    request = GenerationRequest(
        turn_id=turn_id,
        student_id=principal.user_id,
        goal=payload.goal,
        session_minutes=preferences.session_minutes,
        # 资料模式下白名单默认就是资料里的知识点：学生贴了什么，就只允许
        # 生成什么，校验器仍然独立把关。
        whitelist=_generation_whitelist(
            payload.whitelist
            or ([ref for ref, _ in materials] if materials else None)
        ),
        require_plan_approval=bool(turn_row["require_plan_approval"]),
    )
    plan_source: Literal["model", "materials"] = "model"
    outcome = generate_plan(request, model_client=_get_model_client())

    # 模型不可用但给了课程资料：按资料顺序生成线性计划。降级是显式的，
    # 响应里 plan_source=materials，前端据此标注"演示模式"。
    if (
        not outcome.ok
        and materials
        and outcome.error is not None
        and outcome.error.code is GenerationErrorCode.MODEL_UNAVAILABLE
    ):
        fallback = generate_plan_from_materials(request, materials)
        if fallback.ok:
            outcome = fallback
            plan_source = "materials"

    if not outcome.ok:
        assert outcome.error is not None
        raise _map_generation_error(outcome.error)

    plan = outcome.plan
    assert plan is not None

    # 生成成功后只读当前生效版本：首版由 PLAN_VALIDATED hook 落库并置指针，
    # 这里再建版本会产生双版本。
    try:
        conn = get_connection()
        try:
            row = conn.execute(
                "SELECT plan_version FROM turns WHERE turn_id = ?", (turn_id,)
            ).fetchone()
        finally:
            conn.close()
    except sqlite3.Error as exc:
        raise ApiError(503, "STORAGE_UNAVAILABLE", "storage read failed") from exc

    plan_version = None if row is None else row["plan_version"]
    if plan_version is None:
        logger.warning(
            "plan generate: plan_version missing after PLAN_VALIDATED (turn=%s)",
            turn_id,
        )
        raise ApiError(
            500,
            GenerationErrorCode.PLAN_EVENT_REJECTED.value,
            GENERATION_ERROR_MESSAGES[GenerationErrorCode.PLAN_EVENT_REJECTED],
        )

    dumped = plan.model_dump()
    return PlanGenerateResponse(
        turn_id=turn_id,
        plan_version=int(plan_version),
        attempts=outcome.attempts_used,
        validated=True,
        plan_source=plan_source,
        plan=CurrentPlanBody(
            plan_id=dumped.get("plan_id"),
            nodes=list(dumped.get("nodes") or []),
            dependencies=list(dumped.get("dependencies") or []),
        ),
    )


@router.post(
    "/{turn_id}/assistant/chat",
    response_model=TutorChatResponse,
)
def tutor_chat(
    turn_id: str,
    payload: TutorChatRequest,
    principal: Annotated[Principal, Depends(require_student)],
) -> TutorChatResponse:
    """学生端计划感知问答：只读当前计划，不写库、不迁移状态。"""
    clause = turn_scope(principal)
    try:
        conn = get_connection()
        try:
            turn_row = service.load_scoped_turn(
                conn, turn_id, clause.sql_fragment, clause.params
            )
        finally:
            conn.close()
    except sqlite3.Error as exc:
        raise ApiError(503, "STORAGE_UNAVAILABLE", "storage read failed") from exc

    if turn_row is None:
        _log_turn_miss(turn_id, principal)
        raise ApiError(404, "TURN_NOT_FOUND", "turn not found")

    try:
        answer = ask_tutor(
            turn_id=turn_id,
            node_ref=payload.node_ref,
            message=payload.message,
            history=payload.history,
            client=_get_tutor_client(),
        )
    except TutorError as exc:
        raise ApiError(exc.status, exc.code, exc.message) from exc

    return TutorChatResponse(
        reply=answer.reply,
        model_id=answer.model_id,
        node_ref=answer.node_ref,
        node_title=answer.node_title,
        plan_version=answer.plan_version,
        suggestions=answer.suggestions,
    )


@router.post("/{turn_id}/advice", response_model=TurnAdviceResponse)
def turn_advice(
    turn_id: str,
    principal: Annotated[Principal, Depends(require_student)],
) -> TurnAdviceResponse:
    """基于当前计划、步骤与学习偏好生成一条学习建议；模型不可用则规则兜底。"""
    clause = turn_scope(principal)
    try:
        conn = get_connection()
        try:
            turn_row = service.load_scoped_turn(
                conn, turn_id, clause.sql_fragment, clause.params
            )
        finally:
            conn.close()
    except sqlite3.Error as exc:
        raise ApiError(503, "STORAGE_UNAVAILABLE", "storage read failed") from exc

    if turn_row is None:
        _log_turn_miss(turn_id, principal)
        raise ApiError(404, "TURN_NOT_FOUND", "turn not found")

    try:
        advice = generate_advice(
            turn_id=turn_id,
            student_id=principal.user_id,
            client=_get_advice_client(),
        )
    except AdviceError as exc:
        raise ApiError(exc.status, exc.code, exc.message) from exc

    return TurnAdviceResponse(
        text=advice.text,
        source=advice.source,
        model_id=advice.model_id,
        weak_nodes=advice.weak_nodes,
        generated_at=advice.generated_at,
    )


@router.post("/{turn_id}/plan/reject", response_model=PlanRejectResponse)
def reject_turn_plan(
    turn_id: str,
    payload: PlanRejectRequest,
    principal: Annotated[Principal, Depends(get_principal)],
) -> PlanRejectResponse:
    reason = payload.reason.strip()
    if not reason or len(reason) > MAX_REJECT_REASON_LENGTH:
        raise ApiError(422, "GENERATION_REQUEST_INVALID", "reason: invalid")

    clause = turn_scope(principal)
    conn = get_connection()
    version = 0
    try:
        turn_row = service.load_scoped_turn(
            conn, turn_id, clause.sql_fragment, clause.params
        )
        if turn_row is None:
            _log_turn_miss(turn_id, principal)
            raise ApiError(404, "TURN_NOT_FOUND", "turn not found")

        status = _require_turn_status(turn_row["status"], turn_id)
        if status is not _REJECT_ALLOWED_STATUS:
            raise ApiError(
                409,
                GenerationErrorCode.GENERATION_STATE_NOT_ALLOWED.value,
                "turn state does not allow reject",
            )

        pointer = turn_row["plan_version"]
        if pointer is None:
            raise ApiError(
                409,
                GenerationErrorCode.GENERATION_STATE_NOT_ALLOWED.value,
                "no active plan",
            )

        active = plan_version_store.get_version(conn, turn_id, int(pointer))
        if active is None or active.status is not PlanVersionStatus.APPLIED:
            raise ApiError(
                409,
                GenerationErrorCode.GENERATION_STATE_NOT_ALLOWED.value,
                "no active plan",
            )

        if principal.role is Role.TEACHER:
            # 教师驳回：把计划级门禁退回 DRAFT，学生可重新生成。
            # 与学生“退回修订”不同，这里不插入 metadata-only 版本；
            # 同时作废学生此前留下的 pending 版本，避免后续放行误用。
            if len(reason) > 200:
                raise ApiError(422, "GENERATION_REQUEST_INVALID", "reason: too long")
            gate_row = conn.execute(
                "SELECT gate_id FROM gates WHERE turn_id = ? "
                "AND gate_kind = 'PLAN_APPROVAL' AND submitted_at IS NULL "
                "ORDER BY rowid DESC LIMIT 1",
                (turn_id,),
            ).fetchone()
            if gate_row is None:
                raise ApiError(409, "GATE_NOT_RESOLVED", "no pending plan gate")
            gate_id = str(gate_row["gate_id"])
            try:
                apply_event(
                    turn_id,
                    TurnEvent.PLAN_GATE_REJECTED,
                    {"gate_id": gate_id, "reason": reason},
                    expected_seq=int(turn_row["seq"]),
                )
            except SchedulerError as exc:
                if exc.code in (
                    SchedulerErrorCode.GATE_NOT_RESOLVED,
                    SchedulerErrorCode.GUARD_FAILED,
                    SchedulerErrorCode.INVALID_TRANSITION,
                    SchedulerErrorCode.SEQ_CONFLICT,
                    SchedulerErrorCode.STATE_INCONSISTENT,
                ):
                    raise ApiError(409, exc.code.value, str(exc)) from exc
                raise ApiError(503, "STORAGE_UNAVAILABLE", "storage write failed") from exc
            with _immediate_txn(conn):
                plan_version_store.void_pending(
                    conn, turn_id, plan_version_store.next_version(conn, turn_id)
                )
            version = int(pointer)
            log_auth_event(
                "plan_reject",
                "allow",
                user=principal.user_id,
                reason=f"teacher-reject:{version}",
                target=turn_id,
            )
            return PlanRejectResponse(
                turn_id=turn_id,
                version=version,
                plan_status="rejected",
                next_action="regenerate",
            )

        with _immediate_txn(conn):
            version = plan_version_store.next_version(conn, turn_id)
            superseded = plan_version_store.mark_superseded(conn, turn_id, version)
            if superseded > 1:
                raise sqlite3.IntegrityError("multiple pending versions")
            plan_version_store.insert_version(
                conn,
                turn_id=turn_id,
                version=version,
                status=PlanVersionStatus.PENDING,
                source=PlanVersionSource.DIRECT,
                plan_content=_REJECT_PLAN_CONTENT,
                content_state=ContentState.METADATA_ONLY,
                reason=reason,
                created_by=principal.user_id,
                created_at=_utc_now(),
                rebased_from=int(pointer),
            )
    except ApiError:
        raise
    except sqlite3.IntegrityError as exc:
        raise ApiError(
            409,
            GenerationErrorCode.GENERATION_STATE_NOT_ALLOWED.value,
            "plan version conflict",
        ) from exc
    except sqlite3.Error as exc:
        raise ApiError(503, "STORAGE_UNAVAILABLE", "storage write failed") from exc
    finally:
        conn.close()

    log_auth_event(
        "plan_reject",
        "allow",
        user=principal.user_id,
        reason=f"reject:{version}",
        target=turn_id,
    )
    return PlanRejectResponse(
        turn_id=turn_id,
        version=version,
        plan_status=str(PlanVersionStatus.PENDING),
        next_action="regenerate",
    )


@router.post("/{turn_id}/plan/approve", response_model=PlanApproveResponse)
def approve_turn_plan(
    turn_id: str,
    principal: Annotated[Principal, Depends(require_teacher)],
) -> PlanApproveResponse:
    """教师放行计划级门禁：应用待生效版本（如有）并材料化执行图。

    只有开启 ``require_plan_approval`` 的回合才会停在 PENDING_GATE；
    普通回合没有 PLAN_APPROVAL 闸门，直接 409。
    """
    row = _fetch_turn_row(turn_id, principal)
    if row is None:
        _log_turn_miss(turn_id, principal)
        raise ApiError(404, "TURN_NOT_FOUND", "turn not found")

    status = _require_turn_status(row["status"], turn_id)
    if status is not TurnStatus.PENDING_GATE:
        raise ApiError(
            409,
            GenerationErrorCode.GENERATION_STATE_NOT_ALLOWED.value,
            "turn state does not allow plan approval",
        )

    try:
        conn = get_connection()
        try:
            gate = conn.execute(
                "SELECT gate_id FROM gates WHERE turn_id = ? "
                "AND gate_kind = 'PLAN_APPROVAL' AND submitted_at IS NULL "
                "ORDER BY rowid DESC LIMIT 1",
                (turn_id,),
            ).fetchone()
        finally:
            conn.close()
    except sqlite3.Error as exc:
        raise ApiError(503, "STORAGE_UNAVAILABLE", "storage read failed") from exc

    if gate is None:
        raise ApiError(409, "GATE_NOT_RESOLVED", "no pending plan gate")
    gate_id = str(gate["gate_id"])

    try:
        apply_event(
            turn_id,
            TurnEvent.GATE_RESOLVED,
            {
                "gate_id": gate_id,
                "gate_submitted": True,
                "has_next": False,
                "gate_kind": "PLAN_APPROVAL",
            },
            expected_seq=int(row["seq"]),
        )
    except SchedulerError as exc:
        if exc.code in (
            SchedulerErrorCode.GATE_NOT_RESOLVED,
            SchedulerErrorCode.GUARD_FAILED,
            SchedulerErrorCode.INVALID_TRANSITION,
            SchedulerErrorCode.SEQ_CONFLICT,
            SchedulerErrorCode.STATE_INCONSISTENT,
        ):
            raise ApiError(409, exc.code.value, str(exc)) from exc
        raise ApiError(503, "STORAGE_UNAVAILABLE", "storage write failed") from exc
    except sqlite3.Error as exc:
        raise ApiError(503, "STORAGE_UNAVAILABLE", "storage write failed") from exc

    try:
        conn = get_connection()
        try:
            row_after = conn.execute(
                "SELECT status, plan_version FROM turns WHERE turn_id = ?",
                (turn_id,),
            ).fetchone()
            steps = conn.execute(
                "SELECT COUNT(*) AS n FROM steps WHERE turn_id = ?", (turn_id,)
            ).fetchone()
        finally:
            conn.close()
    except sqlite3.Error as exc:
        raise ApiError(503, "STORAGE_UNAVAILABLE", "storage read failed") from exc

    log_auth_event(
        "plan_approve",
        "allow",
        user=principal.user_id,
        reason="approve",
        target=turn_id,
    )
    plan_version = None if row_after is None else row_after["plan_version"]
    return PlanApproveResponse(
        turn_id=turn_id,
        gate_id=gate_id,
        plan_version=None if plan_version is None else int(plan_version),
        status=_require_turn_status(
            row_after["status"] if row_after is not None else "FAILED", turn_id
        ),
        steps_created=0 if steps is None else int(steps["n"]),
    )


@router.get("/{turn_id}/events", response_model=TurnEventListResponse)
def list_turn_events(
    turn_id: str,
    principal: Annotated[Principal, Depends(get_principal)],
    after_seq: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
) -> JSONResponse:
    if _fetch_turn_row(turn_id, principal) is None:
        _log_turn_miss(turn_id, principal)
        raise ApiError(404, "TURN_NOT_FOUND", "turn not found")

    try:
        conn = get_connection()
        try:
            # 多取一条判断有没有下一页：COUNT(*) 要在同一事务里再查一次，
            # 而 events 是只增表，limit+1 足够且不会读到半页。
            rows = conn.execute(
                "SELECT event_id, type, payload, seq, created_at FROM events "
                "WHERE turn_id = ? AND seq > ? ORDER BY seq ASC LIMIT ?",
                (turn_id, after_seq, limit + 1),
            ).fetchall()
        finally:
            conn.close()
    except sqlite3.Error as exc:
        raise ApiError(503, "STORAGE_UNAVAILABLE", "storage read failed") from exc

    has_more = len(rows) > limit
    body = TurnEventListResponse(
        items=[
            TurnEventItem(
                event_id=row["event_id"],
                type=row["type"],
                payload=_decode_payload(row["payload"]),
                seq=int(row["seq"]),
                created_at=row["created_at"],
            )
            for row in rows[:limit]
        ],
        has_more=has_more,
    ).model_dump()
    return JSONResponse(content=body, headers={"Cache-Control": "no-store"})


def _replay_entry_view(entry: ReplayEntryDomain) -> TurnReplayEntry:
    return TurnReplayEntry(
        event_id=entry.event_id,
        seq=entry.seq,
        type=entry.type,
        payload=dict(entry.payload),
        created_at=entry.created_at,
        from_state=entry.from_state,
        to_state=entry.to_state,
        is_transition=entry.is_transition,
        is_divergence=entry.is_divergence,
    )


@router.get("/{turn_id}/replay", response_model=TurnReplayResponse)
def replay_turn(
    turn_id: str,
    principal: Annotated[Principal, Depends(get_principal)],
    target_seq: Annotated[int | None, Query()] = None,
    after_seq: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
) -> JSONResponse:
    """只读推演：在 target_seq 处回放该回合并给出一致性结论。"""
    started = time.monotonic()
    row = _fetch_turn_row(turn_id, principal)
    if row is None:
        _log_turn_miss(turn_id, principal)
        raise ApiError(404, "TURN_NOT_FOUND", "turn not found")

    if target_seq is not None and target_seq < 1:
        raise ApiError(422, "REPLAY_TARGET_INVALID", "目标序号必须大于等于 1")

    status = _require_turn_status(row["status"], turn_id)
    try:
        report = replay_turn_at(
            turn_id,
            current_status=status,
            current_seq=int(row["seq"]),
            target_seq=target_seq,
            window=ReplayWindow(after_seq=after_seq, limit=limit),
            conn_factory=get_connection,
        )
    except SchedulerError as exc:
        if exc.code in (
            SchedulerErrorCode.REPLAY_TARGET_UNREACHABLE,
            SchedulerErrorCode.REPLAY_TARGET_INVALID,
        ):
            raise ApiError(422, exc.code.value, str(exc)) from exc
        raise ApiError(503, "STORAGE_UNAVAILABLE", "storage read failed") from exc
    except sqlite3.Error as exc:
        raise ApiError(503, "STORAGE_UNAVAILABLE", "storage read failed") from exc

    payload = TurnReplayResponse(
        turn_id=report.turn_id,
        target_seq=report.target_seq,
        max_seq=report.max_seq,
        state=None if report.state is None else str(report.state),
        next_seq=report.next_seq,
        event_count=report.event_count,
        consistent=report.consistent,
        first_divergence=report.first_divergence,
        divergence_reason=(
            None
            if report.divergence_reason is None
            else str(report.divergence_reason.value)
        ),
        matches_current=report.matches_current,
        entries=[_replay_entry_view(entry) for entry in report.entries],
        has_more=report.has_more,
    ).model_dump()

    log_auth_event(
        "scope",
        "allow",
        user=principal.user_id,
        reason="replay",
        target=turn_id,
    )
    logger.info(
        "turn_replay turn_id=%s target_seq=%s event_count=%s consistent=%s "
        "first_divergence=%s divergence_reason=%s elapsed_ms=%.2f",
        report.turn_id,
        report.target_seq,
        report.event_count,
        report.consistent,
        report.first_divergence,
        None
        if report.divergence_reason is None
        else REASON_MESSAGES[report.divergence_reason],
        (time.monotonic() - started) * 1000,
    )
    return JSONResponse(content=payload, headers={"Cache-Control": "no-store"})


def _load_step_row(turn_id: str, order_no: int) -> sqlite3.Row | None:
    try:
        conn = get_connection()
        try:
            return conn.execute(
                "SELECT status FROM steps WHERE turn_id = ? AND order_no = ?",
                (turn_id, order_no),
            ).fetchone()
        finally:
            conn.close()
    except sqlite3.Error as exc:
        raise ApiError(503, "STORAGE_UNAVAILABLE", "storage read failed") from exc


def _next_order_no(turn_id: str, order_no: int) -> int | None:
    try:
        conn = get_connection()
        try:
            row = conn.execute(
                "SELECT MIN(order_no) AS n FROM steps "
                "WHERE turn_id = ? AND order_no > ?",
                (turn_id, order_no),
            ).fetchone()
        finally:
            conn.close()
    except sqlite3.Error as exc:
        raise ApiError(503, "STORAGE_UNAVAILABLE", "storage read failed") from exc
    return None if row is None or row["n"] is None else int(row["n"])


def _step_progress(turn_id: str, order_no: int) -> StepProgressResponse:
    """读回步进后的事实：步状态、回合状态与游标都由库决定，路由不猜。"""
    try:
        conn = get_connection()
        try:
            step = conn.execute(
                "SELECT status FROM steps WHERE turn_id = ? AND order_no = ?",
                (turn_id, order_no),
            ).fetchone()
            turn = conn.execute(
                "SELECT status, seq FROM turns WHERE turn_id = ?", (turn_id,)
            ).fetchone()
            nxt = conn.execute(
                "SELECT MIN(order_no) AS n FROM steps "
                "WHERE turn_id = ? AND order_no > ?",
                (turn_id, order_no),
            ).fetchone()
        finally:
            conn.close()
    except sqlite3.Error as exc:
        raise ApiError(503, "STORAGE_UNAVAILABLE", "storage read failed") from exc
    if step is None or turn is None:
        raise ApiError(404, "STEP_NOT_FOUND", "step not found")
    next_order_no = None if nxt is None or nxt["n"] is None else int(nxt["n"])
    return StepProgressResponse(
        turn_id=turn_id,
        order_no=order_no,
        step_status=str(step["status"]),
        turn_status=_require_turn_status(turn["status"], turn_id),
        seq=int(turn["seq"]),
        has_next=next_order_no is not None,
        next_order_no=next_order_no,
    )


def _map_step_error(exc: SchedulerError) -> ApiError:
    """状态机拒绝步进时的对外语义：并发冲突与状态不允许都是 409，存储才是 503。"""
    if exc.code is SchedulerErrorCode.SEQ_CONFLICT:
        return ApiError(409, "SEQ_CONFLICT", "回合已被推进，请刷新后重试")
    if exc.code in (
        SchedulerErrorCode.INVALID_TRANSITION,
        SchedulerErrorCode.PLAN_NOT_VALIDATED,
        SchedulerErrorCode.GATE_NOT_RESOLVED,
        SchedulerErrorCode.GUARD_FAILED,
    ):
        return ApiError(409, exc.code.value, "当前状态不允许该步进操作")
    if exc.code is SchedulerErrorCode.STATE_INCONSISTENT:
        return ApiError(500, "STATE_INCONSISTENT", "turn state is inconsistent")
    return ApiError(503, "STORAGE_UNAVAILABLE", "storage write failed")


@router.post(
    "/{turn_id}/steps/{order_no}/start", response_model=StepProgressResponse
)
def start_turn_step(
    turn_id: str,
    order_no: Annotated[int, PathParam(ge=1, le=200)],
    principal: Principal = Depends(require_student),
) -> StepProgressResponse:
    row = _fetch_turn_row(turn_id, principal)
    if row is None:
        _log_turn_miss(turn_id, principal)
        raise ApiError(404, "TURN_NOT_FOUND", "turn not found")
    step = _load_step_row(turn_id, order_no)
    if step is None:
        raise ApiError(404, "STEP_NOT_FOUND", "step not found")
    if str(step["status"]) != StepStatus.PENDING.value:
        raise ApiError(409, "STEP_NOT_PENDING", "step is not pending")
    try:
        apply_event(
            turn_id,
            TurnEvent.STEP_STARTED,
            {"order_no": order_no},
            expected_seq=int(row["seq"]),
        )
    except SchedulerError as exc:
        raise _map_step_error(exc) from exc
    except sqlite3.Error as exc:
        raise ApiError(503, "STORAGE_UNAVAILABLE", "storage write failed") from exc
    log_auth_event(
        "step", "allow", user=principal.user_id, reason="start", target=turn_id
    )
    return _step_progress(turn_id, order_no)


@router.post(
    "/{turn_id}/steps/{order_no}/complete", response_model=StepProgressResponse
)
def complete_turn_step(
    turn_id: str,
    order_no: Annotated[int, PathParam(ge=1, le=200)],
    principal: Principal = Depends(require_student),
) -> StepProgressResponse:
    row = _fetch_turn_row(turn_id, principal)
    if row is None:
        _log_turn_miss(turn_id, principal)
        raise ApiError(404, "TURN_NOT_FOUND", "turn not found")
    step = _load_step_row(turn_id, order_no)
    if step is None:
        raise ApiError(404, "STEP_NOT_FOUND", "step not found")
    if str(step["status"]) != StepStatus.RUNNING.value:
        raise ApiError(409, "STEP_NOT_RUNNING", "step is not running")
    # KP 过关闸门：只对配置了 mastery spec 的节点生效；未配置节点保持原流程。
    conn = get_connection()
    try:
        allowed = mastery_service.can_complete(conn, turn_id, order_no)
    except mastery_service.MasteryError as exc:
        raise ApiError(exc.status_code, exc.code, exc.message) from exc
    except sqlite3.Error as exc:
        raise ApiError(503, "STORAGE_UNAVAILABLE", "mastery unreadable") from exc
    finally:
        conn.close()
    if not allowed:
        raise ApiError(409, "MASTERY_NOT_PASSED", "请先完成当前知识点的过关判定")
    # has_next / next_order_no 必须与 steps 表严格一致，否则守卫判 GUARD_FAILED；
    # 这里由库决定"下一步是谁"，路由只做搬运。
    next_order_no = _next_order_no(turn_id, order_no)
    try:
        apply_event(
            turn_id,
            TurnEvent.STEP_COMPLETED,
            {
                "order_no": order_no,
                "has_next": next_order_no is not None,
                "next_order_no": next_order_no,
            },
            expected_seq=int(row["seq"]),
        )
    except SchedulerError as exc:
        raise _map_step_error(exc) from exc
    except sqlite3.Error as exc:
        raise ApiError(503, "STORAGE_UNAVAILABLE", "storage write failed") from exc
    log_auth_event(
        "step", "allow", user=principal.user_id, reason="complete", target=turn_id
    )
    return _step_progress(turn_id, order_no)


STREAM_MODEL_TIMEOUT_S = 20.0
STREAM_MODEL_MAX_CHARS = 200
STREAM_MODE_PATTERN = "^(auto|stub)$"

_STREAM_SYSTEM_PROMPT = (
    "你是 ScaffoldTutor 的课堂助手。用中文回答，控制在 200 字以内，"
    "先给结论再给一个可执行的下一步；不要罗列与主题无关的内容。"
)


def _stream_messages(topic: str) -> list[dict[str, str]]:
    """课堂首轮提问：学生刚建了回合，主题就是唯一上下文。"""
    return [
        {"role": "system", "content": _STREAM_SYSTEM_PROMPT},
        {"role": "user", "content": f"学习主题：{topic}"},
    ]


def _split_model_text(response: ModelResponse) -> list[str]:
    """把非流式回复切成可展示的分片（按行优先，超长再硬切）。"""
    text = response.text.strip()
    if not text:
        return []
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    chunks: list[str] = []
    for line in lines or [text]:
        while len(line) > STREAM_MODEL_MAX_CHARS:
            chunks.append(line[:STREAM_MODEL_MAX_CHARS])
            line = line[STREAM_MODEL_MAX_CHARS:]
        chunks.append(line)
    return chunks


def _model_stream_chunks(topic: str) -> tuple[str, list[str]] | None:
    """尝试调用真实模型；不可用时返回 None，由调用方降级为桩文本。

    刻意在此吞掉所有异常：课堂首屏不允许因为模型故障白屏，降级必须发生在
    服务端并在 `meta` 帧里标注原因，前端据此显示"桩模式"徽标。
    """
    client = OpenAICompatHttpClient()
    if not client.configured:
        return None
    try:
        response = client.complete(
            _stream_messages(topic), timeout_s=STREAM_MODEL_TIMEOUT_S
        )
    except Exception:  # noqa: BLE001 - 模型故障一律降级，不阻断课堂
        logger.warning("stream model call failed; falling back to stub", exc_info=True)
        return None
    chunks = _split_model_text(response)
    if not chunks:
        return None
    return response.model_id, chunks


@router.get("/{turn_id}/stream")
async def stream_turn(
    turn_id: str,
    principal: Annotated[Principal, Depends(get_principal)],
    mode: Annotated[str, Query(pattern=STREAM_MODE_PATTERN)] = "auto",
) -> StreamingResponse:
    # 同步 sqlite 读放到线程池：async 路由里直接查库会阻塞事件循环，
    # 一个慢查询会拖住同进程内的所有流。
    row = await run_in_threadpool(_fetch_turn_row, turn_id, principal)

    if row is None:
        _log_turn_miss(turn_id, principal)
        raise ApiError(404, "TURN_NOT_FOUND", "turn not found")

    topic: str = row["topic"]

    async def event_generator() -> AsyncIterator[bytes]:
        try:
            resolved = (
                None
                if mode == "stub"
                else await run_in_threadpool(_model_stream_chunks, topic)
            )
            if resolved is None:
                chunks = build_chunks(topic)
                reason = "stub_requested" if mode == "stub" else "model_unavailable"
                yield encode_meta({"model_mode": "stub", "reason": reason})
            else:
                model_id, chunks = resolved
                yield encode_meta({"model_mode": "model", "model_id": model_id})

            for index, text in enumerate(chunks, start=1):
                if index == 1:
                    # 首帧立即推送（不 sleep），保证首帧 < 1.5s
                    yield encode_chunk(index, text)
                else:
                    await asyncio.sleep(CHUNK_INTERVAL_MS / 1000.0)
                    yield encode_chunk(index, text)
            yield encode_done()
        except Exception:
            # 流中断必须留痕：只回固定文案会让线上完全无法定位（曾经是裸吞）。
            logger.exception("turn %s stream aborted", turn_id)
            yield encode_error("INTERNAL_ERROR", "stream aborted")

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            # 反代默认会缓冲 SSE，导致"逐字输出"变成"一次性输出"。
            "Cache-Control": "no-store",
            "X-Accel-Buffering": "no",
        },
    )


def _encode_stream_frame(frame: dict[str, object]) -> bytes:
    kind = frame["type"]
    if kind == "chunk":
        return encode_chunk(int(frame["seq"]), str(frame["text"]))  # type: ignore[arg-type]
    if kind == "done":
        return encode_done()
    return encode_error(str(frame["code"]), str(frame["message"]))


_stores: tuple[ResultCache, NegativeCache | None] | None = None
_service: LightweightStreamService | None = None


def _build_stores(settings: LightweightConfig) -> tuple[ResultCache, NegativeCache | None]:
    """缓存实例必须跨请求复用，否则命中率恒为 0（进程内 LRU 的 C2 裁决）。"""
    cache = ResultCache(
        ttl_seconds=settings.cache_ttl_seconds,
        max_entries=settings.cache_max_entries,
        enabled=settings.cache_enabled,
    )
    negative = (
        _negative_from_settings(settings, positive_capacity=cache.max_entries)
        if settings.negative_cache_enabled
        else None
    )
    return cache, negative


def _get_stores(settings: LightweightConfig) -> tuple[ResultCache, NegativeCache | None]:
    global _stores
    if _stores is None:
        _stores = _build_stores(settings)
    return _stores


def get_lightweight_stream_service() -> LightweightStreamService:
    """按仓库配置构造轻量化流式服务；配置缺失由运行时给出错误帧而不是 500。

    缓存实例进程内单例；只有 `LW_STAGE_RELOAD_ON_REQUEST` 打开时才按请求重建
    stage 目录与路由（C1：stage 来源是 YAML，改文件后不必重启进程）。
    """
    global _service
    settings = load_config()
    cache, negative = _get_stores(settings)
    if _service is not None and not settings.stage_reload_on_request:
        return _service
    root = Path(__file__).resolve().parents[2]
    catalog = load_stages(root)
    try:
        ensure_catalog_usable(catalog)
    except LightweightError as exc:
        # 空阶段集合属于配置错误，按既有错误映射在装配点直接拒绝。
        raise ApiError(422, exc.code.value, exc.message) from exc
    try:
        config = RoutingConfig.load(root / settings.route_config_path)
    except LightweightError:
        # 路由配置坏掉时不阻断建流，交给运行时按帧返回 ROUTE_CONFIG_INVALID。
        config = RoutingConfig.from_mapping(
            {"tiers": {"unset": "unset"}, "routes": []}, source="<unavailable>"
        )
    runtime = LightweightRuntime(
        Router(catalog, config), cache=cache, negative_cache=negative
    )
    _service = LightweightStreamService(
        runtime,
        OpenAICompatHttpClient(),
        timeout_seconds=settings.stream_timeout_seconds,
        chunk_max_chars=settings.stream_chunk_max_chars,
    )
    return _service


def _negative_from_settings(settings: LightweightConfig, *, positive_capacity: int):
    enabled, ttl, capacity, allowlist, error = negative_cache_settings(
        settings, positive_capacity=positive_capacity
    )
    if not enabled or error is not None:
        return None
    return NegativeCache(
        NegativeCacheConfig(
            enabled=True,
            ttl_seconds=float(ttl),
            max_entries=capacity,
            error_allowlist=frozenset(allowlist),
        )
    )


@router.get("/{turn_id}/stream/lightweight")
async def stream_turn_lightweight(
    turn_id: str,
    principal: Annotated[Principal, Depends(get_principal)],
    service: Annotated[
        LightweightStreamService, Depends(get_lightweight_stream_service)
    ],
    stage: Annotated[str, Query(min_length=1, max_length=64)],
    query: Annotated[str, Query(min_length=1, max_length=2000)],
    schema_name: Annotated[str, Query(min_length=1, max_length=64)],
    agent_id: Annotated[str, Query(min_length=1, max_length=64)] = "lightweight",
) -> StreamingResponse:
    # 鉴权与 scope 判定复用既有回合读取；turn 不存在或越权统一 404。
    row = await run_in_threadpool(_fetch_turn_row, turn_id, principal)
    if row is None:
        _log_turn_miss(turn_id, principal)
        raise ApiError(404, "TURN_NOT_FOUND", "turn not found")

    if not principal.class_id:
        # 隔离维度不足时禁止复用缓存（C3），也不允许退化成"无隔离"调用。
        raise ApiError(422, "VALIDATION_ERROR", "class_id: missing class scope")
    try:
        scope = build_scope(role=principal.role.value, class_id=principal.class_id)
    except LightweightError as exc:
        raise ApiError(422, "VALIDATION_ERROR", exc.message) from exc

    schema = resolve_schema(schema_name)
    if schema is None:
        raise ApiError(422, "OUTPUT_SCHEMA_UNKNOWN", "schema_name: unknown schema")

    def run_once() -> RuntimeResult:
        return service.run(
            stage=stage,
            query=query,
            scope=scope,
            agent_id=agent_id,
            turn_id=turn_id,
            schema=schema,
        )

    async def event_generator() -> AsyncIterator[bytes]:
        try:
            result = await asyncio.wait_for(
                run_in_threadpool(run_once),
                timeout=min(
                    STREAM_TIMEOUT_SECONDS,
                    getattr(service, "timeout_seconds", STREAM_TIMEOUT_SECONDS),
                ),
            )
        except (TimeoutError, asyncio.TimeoutError):
            # FR-LW-38：超过 15s 必须发 error 帧并终止，不得再发 done。
            yield _encode_stream_frame(timeout_frame())
            return
        except LightweightError as exc:
            yield encode_error(exc.code.value, exc.message)
            return
        except Exception:
            logger.exception("turn %s lightweight stream aborted", turn_id)
            yield encode_error("INTERNAL_ERROR", "生成失败")
            return
        for frame in frames_for(
            result,
            chunk_max_chars=getattr(service, "chunk_max_chars", MAX_CHUNK_CHARS),
        ):
            yield _encode_stream_frame(frame)

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"},
    )
