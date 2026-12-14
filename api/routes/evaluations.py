from __future__ import annotations

import sqlite3
from contextlib import closing
from datetime import datetime, timezone
from typing import Annotated

from fastapi import APIRouter, Depends, Path, Query

from api.auth.dependencies import require_student, require_teacher
from api.auth.models import Principal
from api.db import get_connection
from api.errors import ApiError
from api.schemas import (
    BreakerView,
    EvaluationConfirmRequest,
    EvaluationDraftRequest,
    EvaluationDraftResponse,
    EvaluationListResponse,
    EvaluationRejectRequest,
    EvaluationsSummaryResponse,
    EvaluationView,
)
from evaluations import evidence, model_draft as model_draft_service, service, store
from evaluations.errors import EvaluationError
from evaluations.models import BreakerRow, EvaluationRow

router = APIRouter(prefix="/api/evaluations", tags=["evaluations"])
turns_router = APIRouter(prefix="/api/turns", tags=["evaluations"])
classes_router = APIRouter(prefix="/api/classes", tags=["evaluations"])

EvaluationId = Annotated[str, Path(min_length=1, max_length=64)]
TurnId = Annotated[str, Path(min_length=1, max_length=64)]


def _api_error(exc: EvaluationError) -> ApiError:
    return ApiError(exc.status_code, exc.code.value, exc.message)


def _evaluation_view(
    conn: sqlite3.Connection, row: EvaluationRow
) -> EvaluationView:
    resolved, _ = evidence.resolve_pins(conn, row.turn_id, row.evidence_pins)
    return EvaluationView(
        evaluation_id=row.evaluation_id,
        turn_id=row.turn_id,
        state=str(row.state),
        source=str(row.source),
        score=row.score,
        comment=row.comment,
        feedback=row.feedback,
        evidence_refs=list(row.evidence_refs),
        evidence_items=resolved,
        pin_missing=bool(row.evidence_refs and not row.evidence_pins),
        invalidated_reason=row.invalidated_reason,
        degraded=row.degraded,
        degrade_reason=row.degrade_reason,
        evidence_hit_rate=row.evidence_hit_rate,
        ai_score=row.ai_score,
        created_at=row.created_at,
        updated_at=row.updated_at,
        confirmed_at=row.confirmed_at,
    )


def _breaker_view(row: BreakerRow) -> BreakerView:
    return BreakerView(
        scope_id=row.scope_id,
        state=str(row.state),
        failure_count=row.failure_count,
        success_count=row.success_count,
        opened_at=row.opened_at,
        updated_at=row.updated_at,
    )


def _unknown_breaker_view(scope_id: str) -> BreakerView:
    """熔断状态读不出来时如实说"未知"，不假装 CLOSED。

    规格 5.4：徽标四语义里"未知"必须可见，否则运营会以为批改正常。
    """
    now = datetime.now(timezone.utc).isoformat()
    return BreakerView(
        scope_id=scope_id,
        state="UNKNOWN",
        failure_count=0,
        success_count=0,
        opened_at=None,
        updated_at=now,
    )


def _owns_class(conn: sqlite3.Connection, class_id: str, teacher_id: str) -> bool:
    row = conn.execute(
        "SELECT 1 FROM classes WHERE class_id = ? AND teacher_id = ?",
        (class_id, teacher_id),
    ).fetchone()
    return row is not None


@router.get("", response_model=EvaluationListResponse)
def list_evaluations(
    class_id: str | None = Query(default=None, max_length=64),
    include_invalidated: bool = Query(default=False),
    limit: int = Query(default=50, ge=1, le=200),
    principal: Principal = Depends(require_teacher),
) -> EvaluationListResponse:
    with closing(get_connection()) as conn:
        rows = store.list_for_teacher(
            conn,
            principal.user_id,
            class_id=class_id,
            include_invalidated=include_invalidated,
            limit=limit,
        )
        items = [_evaluation_view(conn, row) for row in rows]
    return EvaluationListResponse(items=items, total=len(rows))


@router.get("/{evaluation_id}", response_model=EvaluationView)
def get_evaluation(
    evaluation_id: EvaluationId,
    principal: Principal = Depends(require_teacher),
) -> EvaluationView:
    with closing(get_connection()) as conn:
        try:
            row = service.get_for_teacher(
                conn, evaluation_id, principal.user_id
            )
            view = _evaluation_view(conn, row)
        except EvaluationError as exc:
            raise _api_error(exc) from exc
    return view


@router.post("/{evaluation_id}/confirm", response_model=EvaluationView)
def confirm_evaluation(
    evaluation_id: EvaluationId,
    body: EvaluationConfirmRequest,
    principal: Principal = Depends(require_teacher),
) -> EvaluationView:
    with closing(get_connection()) as conn:
        try:
            row = service.confirm(
                conn,
                evaluation_id=evaluation_id,
                teacher_id=principal.user_id,
                score=body.score,
                comment=body.comment,
                feedback=body.feedback,
            )
            conn.commit()
            view = _evaluation_view(conn, row)
        except EvaluationError as exc:
            conn.rollback()
            raise _api_error(exc) from exc
    return view


@router.post("/{evaluation_id}/reject", response_model=EvaluationDraftResponse)
def reject_evaluation(
    evaluation_id: EvaluationId,
    body: EvaluationRejectRequest,
    principal: Principal = Depends(require_teacher),
) -> EvaluationDraftResponse:
    """驳回 AI 草稿；驳回计入比例熔断（连续两次即 OPEN，改走降级批改）。"""
    with closing(get_connection()) as conn:
        conn.execute("BEGIN IMMEDIATE")
        try:
            outcome = service.reject(
                conn,
                evaluation_id=evaluation_id,
                teacher_id=principal.user_id,
                reason=body.reason.strip(),
            )
            conn.commit()
            evaluation_view = _evaluation_view(conn, outcome.evaluation)
        except EvaluationError as exc:
            conn.rollback()
            raise _api_error(exc) from exc
    breaker_view = (
        _breaker_view(outcome.breaker)
        if outcome.breaker is not None
        else _unknown_breaker_view(evaluation_id)
    )
    return EvaluationDraftResponse(
        evaluation=evaluation_view,
        breaker=breaker_view,
        invalid_refs=list(outcome.invalid_refs),
    )


@classes_router.get(
    "/{class_id}/evaluations/summary",
    response_model=EvaluationsSummaryResponse,
)
def evaluations_summary(
    class_id: Annotated[str, Path(min_length=1, max_length=64)],
    principal: Principal = Depends(require_teacher),
) -> EvaluationsSummaryResponse:
    """跨回合的批改质量汇总（教研视角）：三态计数 + 差异率 + 降级数。"""
    with closing(get_connection()) as conn:
        if not _owns_class(conn, class_id, principal.user_id):
            raise ApiError(404, "CLASS_NOT_FOUND", "class not found")
        data = store.summary_for_class(conn, class_id)
    return EvaluationsSummaryResponse(
        class_id=class_id,
        total=int(data["total"] or 0),
        draft=int(data["draft"] or 0),
        confirmed=int(data["confirmed"] or 0),
        invalidated=int(data["invalidated"] or 0),
        degraded=int(data["degraded"] or 0),
        mean_abs_diff=data["mean_abs_diff"],
        hit_rate=data["hit_rate"],
    )


@turns_router.post(
    "/{turn_id}/evaluations/draft", response_model=EvaluationDraftResponse
)
def generate_evaluation_draft(
    turn_id: TurnId,
    body: EvaluationDraftRequest,
    principal: Principal = Depends(require_teacher),
) -> EvaluationDraftResponse:
    with closing(get_connection()) as conn:
        if not _owns_class(conn, body.class_id, principal.user_id):
            raise ApiError(404, "CLASS_NOT_FOUND", "class not found")
        # 模型调用放在写事务之前，避免 SQLite 写锁被 20s 网络等待占住。
        draft = model_draft_service.try_generate(
            conn,
            turn_id=turn_id,
            proposed_refs=body.evidence_refs,
        )
        conn.execute("BEGIN IMMEDIATE")
        try:
            outcome = service.generate_draft(
                conn,
                turn_id=turn_id,
                class_id=body.class_id,
                teacher_id=principal.user_id,
                proposed_refs=body.evidence_refs,
                score=body.score,
                comment=body.comment,
                feedback=body.feedback,
                model_draft=draft,
            )
            conn.commit()
            evaluation_view = _evaluation_view(conn, outcome.evaluation)
        except EvaluationError as exc:
            conn.rollback()
            raise _api_error(exc) from exc
    return EvaluationDraftResponse(
        evaluation=evaluation_view,
        breaker=(
            _breaker_view(outcome.breaker)
            if outcome.breaker is not None
            else _unknown_breaker_view(body.class_id)
        ),
        invalid_refs=list(outcome.invalid_refs),
    )


@turns_router.get("/{turn_id}/evaluation", response_model=EvaluationView)
def get_student_evaluation(
    turn_id: TurnId,
    principal: Principal = Depends(require_student),
) -> EvaluationView:
    with closing(get_connection()) as conn:
        try:
            row = service.get_for_student(conn, turn_id, principal.user_id)
            view = _evaluation_view(conn, row)
        except EvaluationError as exc:
            raise _api_error(exc) from exc
    return view
