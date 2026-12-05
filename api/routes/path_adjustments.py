"""路径调整端点：教师发起建议、教师批准；学生只读自己回合的调整记录。

建议由 `pathplan.planner` 从摘要算出（纯函数），批准才写 `PATH_ADJUSTED` 事件。
学生端不提供"自己批准"的入口——路径调整是教师决策，学生的异议走计划驳回。
"""

from __future__ import annotations

import sqlite3
from typing import Annotated

from fastapi import APIRouter, Depends, Path, Query

from api.auth.dependencies import get_principal, require_teacher
from api.auth.models import Principal, Role
from api.db import get_connection
from api.errors import ApiError
from api.schemas import (
    PathActionView,
    PathAdjustmentListResponse,
    PathAdjustmentView,
    PathChangeView,
    PathLevelChangeView,
    PathDecisionRequest,
    PathDiffResponse,
)
from pathplan import service
from pathplan.errors import PathError
from pathplan.models import PathAdjustmentRow

router = APIRouter(prefix="/api/turns", tags=["path"])
decisions_router = APIRouter(prefix="/api/path", tags=["path"])

TurnId = Annotated[str, Path(min_length=1, max_length=64)]
AdjustmentId = Annotated[str, Path(min_length=1, max_length=64)]


def _api_error(exc: PathError) -> ApiError:
    return ApiError(exc.status_code, str(exc.code), exc.message)


def _view(row: PathAdjustmentRow) -> PathAdjustmentView:
    return PathAdjustmentView(
        adjustment_id=row.adjustment_id,
        turn_id=row.turn_id,
        version=row.version,
        state=row.state,
        actions=[
            PathActionView(
                node_ref=item.node_ref,
                title=item.title,
                action=str(item.action),
                level=item.level,
                reason=item.reason,
            )
            for item in row.actions
        ],
        preference_snapshot=row.preference_snapshot,
        created_at=row.created_at,
        decided_at=row.decided_at,
        note=row.note,
    )


@router.post(
    "/{turn_id}/path/adjustments",
    response_model=PathAdjustmentView,
    status_code=201,
)
def propose_adjustment(
    turn_id: TurnId,
    principal: Principal = Depends(require_teacher),
) -> PathAdjustmentView:
    conn = get_connection()
    try:
        conn.execute("BEGIN IMMEDIATE")
        row = service.propose(conn, turn_id=turn_id, teacher_id=principal.user_id)
        conn.commit()
    except PathError as exc:
        conn.rollback()
        raise _api_error(exc) from exc
    except sqlite3.Error as exc:
        conn.rollback()
        raise ApiError(503, "STORAGE_UNAVAILABLE", "path adjustment unavailable") from exc
    finally:
        conn.close()
    return _view(row)


@router.get("/{turn_id}/path/adjustments", response_model=PathAdjustmentListResponse)
def list_adjustments(
    turn_id: TurnId,
    principal: Principal = Depends(get_principal),
) -> PathAdjustmentListResponse:
    conn = get_connection()
    try:
        rows = service.list_for_turn(
            conn,
            turn_id=turn_id,
            actor_id=principal.user_id,
            is_student=principal.role is Role.STUDENT,
        )
    except PathError as exc:
        raise _api_error(exc) from exc
    finally:
        conn.close()
    items = [_view(row) for row in rows]
    return PathAdjustmentListResponse(items=items, total=len(items))


@router.get("/{turn_id}/path/adjustments/diff", response_model=PathDiffResponse)
def diff_adjustments(
    turn_id: TurnId,
    from_version: Annotated[int | None, Query(ge=1)] = None,
    to_version: Annotated[int | None, Query(ge=1)] = None,
    principal: Principal = Depends(get_principal),
) -> PathDiffResponse:
    conn = get_connection()
    try:
        result = service.compare_versions(
            conn,
            turn_id=turn_id,
            actor_id=principal.user_id,
            is_student=principal.role is Role.STUDENT,
            from_version=from_version,
            to_version=to_version,
        )
    except PathError as exc:
        raise _api_error(exc) from exc
    finally:
        conn.close()
    return PathDiffResponse(
        turn_id=turn_id,
        from_version=result.from_version,
        to_version=result.to_version,
        changes=[
            PathChangeView(
                node_ref=change.node_ref,
                title=change.title,
                from_action=change.from_action,
                to_action=change.to_action,
                change=change.change,
                from_reason=change.from_reason,
                to_reason=change.to_reason,
            )
            for change in result.changes
        ],
        level_changes=[
            PathLevelChangeView(
                node_ref=change.node_ref,
                from_level=change.from_level,
                to_level=change.to_level,
            )
            for change in result.level_changes
        ],
        changed_count=len(result.changes),
    )


@decisions_router.post(
    "/adjustments/{adjustment_id}/approve", response_model=PathAdjustmentView
)
def approve_adjustment(
    adjustment_id: AdjustmentId,
    payload: PathDecisionRequest,
    principal: Principal = Depends(require_teacher),
) -> PathAdjustmentView:
    return _decide(adjustment_id, payload, principal, approve=True)


@decisions_router.post(
    "/adjustments/{adjustment_id}/reject", response_model=PathAdjustmentView
)
def reject_adjustment(
    adjustment_id: AdjustmentId,
    payload: PathDecisionRequest,
    principal: Principal = Depends(require_teacher),
) -> PathAdjustmentView:
    return _decide(adjustment_id, payload, principal, approve=False)


def _decide(
    adjustment_id: str,
    payload: PathDecisionRequest,
    principal: Principal,
    *,
    approve: bool,
) -> PathAdjustmentView:
    conn = get_connection()
    try:
        conn.execute("BEGIN IMMEDIATE")
        row = service.decide(
            conn,
            adjustment_id=adjustment_id,
            teacher_id=principal.user_id,
            approve=approve,
            note=(payload.note or "").strip() or None,
        )
        conn.commit()
    except PathError as exc:
        conn.rollback()
        raise _api_error(exc) from exc
    except sqlite3.Error as exc:
        conn.rollback()
        raise ApiError(503, "STORAGE_UNAVAILABLE", "path adjustment unavailable") from exc
    finally:
        conn.close()
    return _view(row)
