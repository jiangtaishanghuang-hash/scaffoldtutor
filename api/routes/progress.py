"""学习者状态摘要端点：只读重算，不做写入。

鉴权与 assessments 同口径：学生只看自己的回合、教师只看本班，
越权与不存在同样返回 404 TURN_NOT_FOUND（不泄露"存在但属于别人"）。
"""

from __future__ import annotations

import sqlite3
from typing import Annotated

from fastapi import APIRouter, Depends, Path, Query

from api.auth.dependencies import get_principal
from api.auth.models import Principal, Role
from api.db import get_connection
from api.errors import ApiError
from api.schemas import (
    ProgressNodeView,
    ProgressResponse,
    TrendPointView,
    TrendResponse,
    TrendTotalsView,
)
from progress import service

router = APIRouter(prefix="/api/turns", tags=["progress"])

TurnId = Annotated[str, Path(min_length=1, max_length=64)]


def _require_access(conn: sqlite3.Connection, turn_id: str, principal: Principal) -> None:
    if principal.role is Role.STUDENT:
        row = conn.execute(
            "SELECT 1 FROM turns WHERE turn_id = ? AND student_id = ?",
            (turn_id, principal.user_id),
        ).fetchone()
    elif principal.role is Role.TEACHER:
        row = conn.execute(
            "SELECT 1 FROM turns t "
            "JOIN accounts a ON a.user_id = t.student_id "
            "JOIN classes c ON c.class_id = a.class_id "
            "WHERE t.turn_id = ? AND c.teacher_id = ?",
            (turn_id, principal.user_id),
        ).fetchone()
    else:  # pragma: no cover - Role 目前只有两种
        raise ApiError(403, "FORBIDDEN", "role not allowed")
    if row is None:
        raise ApiError(404, "TURN_NOT_FOUND", f"turn {turn_id} not found")


@router.get("/{turn_id}/progress", response_model=ProgressResponse)
def get_progress(
    turn_id: TurnId,
    principal: Principal = Depends(get_principal),
) -> ProgressResponse:
    conn = get_connection()
    try:
        _require_access(conn, turn_id, principal)
        summary = service.summarize(conn, turn_id)
    except sqlite3.Error as exc:
        raise ApiError(
            503, "STORAGE_UNAVAILABLE", "progress unavailable"
        ) from exc
    finally:
        conn.close()
    nodes = [
        ProgressNodeView(
            node_ref=node.node_ref,
            title=node.title,
            level=str(node.level),
            evidence_count=node.evidence_count,
            updated_at=node.updated_at,
            sources=list(node.sources),
            step_status=node.step_status,
            assessment_level=node.assessment_level,
            hint_count=node.hint_count,
            failed_count=node.failed_count,
            submission_count=node.submission_count,
        )
        for node in summary.nodes
    ]
    return ProgressResponse(turn_id=summary.turn_id, nodes=nodes, total=len(nodes))


@router.get("/{turn_id}/trend", response_model=TrendResponse)
def get_trend(
    turn_id: TurnId,
    days: Annotated[int, Query(ge=1, le=60)] = 14,
    principal: Principal = Depends(get_principal),
) -> TrendResponse:
    conn = get_connection()
    try:
        _require_access(conn, turn_id, principal)
        data = service.load_trend(conn, turn_id, days)
    except sqlite3.Error as exc:
        raise ApiError(503, "STORAGE_UNAVAILABLE", "trend unavailable") from exc
    finally:
        conn.close()
    return TrendResponse(
        turn_id=data.turn_id,
        days=data.days,
        start_day=data.start_day,
        end_day=data.end_day,
        points=[
            TrendPointView(
                day=point.day,
                hints=point.hints,
                failed=point.failed,
                completed=point.completed,
                submissions=point.submissions,
                rejected=point.rejected,
            )
            for point in data.points
        ],
        totals=TrendTotalsView(
            hints=data.totals.hints,
            failed=data.totals.failed,
            completed=data.totals.completed,
            submissions=data.totals.submissions,
            rejected=data.totals.rejected,
        ),
    )
