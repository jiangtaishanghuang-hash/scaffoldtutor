"""班级周报端点：教师查看本班一周活动（只读）。"""

from __future__ import annotations

import sqlite3
from contextlib import closing
from typing import Annotated

from fastapi import APIRouter, Depends, Path, Query

from api.auth.audit import log_auth_event
from api.auth.dependencies import require_teacher
from api.auth.errors import class_not_found
from api.auth.models import Principal
from api.db import get_connection
from api.schemas import ClassReportResponse, NodeReportView, StudentReportView
from reports.class_report import DEFAULT_REPORT_DAYS, MAX_REPORT_DAYS, build_report

router = APIRouter(prefix="/api/classes", tags=["reports"])

ClassId = Annotated[str, Path(min_length=1, max_length=64)]


@router.get("/{class_id}/report", response_model=ClassReportResponse)
def class_report(
    class_id: ClassId,
    days: Annotated[int, Query(ge=1, le=MAX_REPORT_DAYS)] = DEFAULT_REPORT_DAYS,
    principal: Principal = Depends(require_teacher),
) -> ClassReportResponse:
    """按窗口统计本班活动。

    窗口右端取该班最后一条事件所在日，不取 `now`——同一份数据任何时候打开
    都该是同一张表；没有事件时返回"今天"的空报告。
    """
    with closing(get_connection()) as conn:
        if not _owns_class(conn, class_id, principal.user_id):
            log_auth_event(
                "scope",
                "deny",
                user=principal.user_id,
                reason="class_not_found",
                target=class_id,
            )
            raise class_not_found()
        report = build_report(conn, class_id=class_id, days=days)

    log_auth_event(
        "report", "allow", user=principal.user_id, reason="class_report", target=class_id
    )
    return ClassReportResponse(
        class_id=report.class_id,
        days=report.days,
        start_date=report.start_date,
        end_date=report.end_date,
        student_count=report.student_count,
        active_students=report.active_students,
        turns=report.turns,
        completed=report.completed,
        hints=report.hints,
        failed=report.failed,
        rejected=report.rejected,
        submissions=report.submissions,
        assessments=report.assessments,
        degraded_evaluations=report.degraded_evaluations,
        confirmed_evaluations=report.confirmed_evaluations,
        mean_abs_diff=report.mean_abs_diff,
        hit_rate=report.hit_rate,
        previous_start_date=report.previous_start_date,
        previous_end_date=report.previous_end_date,
        previous_turns=report.previous_turns,
        previous_completed=report.previous_completed,
        previous_hints=report.previous_hints,
        previous_failed=report.previous_failed,
        previous_submissions=report.previous_submissions,
        students=[
            StudentReportView(
                student_id=item.student_id,
                display_name=item.display_name,
                turns=item.turns,
                completed=item.completed,
                hints=item.hints,
                failed=item.failed,
                rejected=item.rejected,
                submissions=item.submissions,
                assessments=item.assessments,
                last_activity=item.last_activity,
                previous_completed=item.previous_completed,
                previous_hints=item.previous_hints,
            )
            for item in report.students
        ],
        nodes=[
            NodeReportView(
                node_ref=item.node_ref,
                title=item.title,
                hints=item.hints,
                failed=item.failed,
                completed=item.completed,
                rejected=item.rejected,
                submissions=item.submissions,
            )
            for item in report.nodes
        ],
    )


def _owns_class(conn: sqlite3.Connection, class_id: str, teacher_id: str) -> bool:
    row = conn.execute(
        "SELECT 1 FROM classes WHERE class_id = ? AND teacher_id = ?",
        (class_id, teacher_id),
    ).fetchone()
    return row is not None
