"""班级「学生 × 知识点」矩阵端点：教师看谁卡在哪个知识点（只读）。"""

from __future__ import annotations

from contextlib import closing
from typing import Annotated

from fastapi import APIRouter, Depends, Path, Query

from api.auth.audit import log_auth_event
from api.auth.dependencies import require_teacher
from api.auth.errors import class_not_found
from api.auth.models import Principal
from api.db import get_connection
from api.schemas import (
    ClassMatrixResponse,
    MatrixCellView,
    MatrixNodeView,
    MatrixStudentView,
)
from reports.class_report import DEFAULT_REPORT_DAYS, MAX_REPORT_DAYS
from reports.matrix import build_matrix

router = APIRouter(prefix="/api/classes", tags=["reports"])

ClassId = Annotated[str, Path(min_length=1, max_length=64)]


def _owns_class(conn, class_id: str, teacher_id: str) -> bool:
    row = conn.execute(
        "SELECT 1 FROM classes WHERE class_id = ? AND teacher_id = ?",
        (class_id, teacher_id),
    ).fetchone()
    return row is not None


@router.get("/{class_id}/matrix", response_model=ClassMatrixResponse)
def class_matrix(
    class_id: ClassId,
    days: Annotated[int, Query(ge=1, le=MAX_REPORT_DAYS)] = DEFAULT_REPORT_DAYS,
    principal: Principal = Depends(require_teacher),
) -> ClassMatrixResponse:
    """按「学生 × 知识点」汇总窗口内证据。

    与周报分开：周报答"这周班级发生了什么"，矩阵答"谁卡在哪个知识点"。
    行含全班学生（零记录也出现），列含课程节点与窗口内出现过的节点。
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
        report = build_matrix(conn, class_id=class_id, days=days)

    log_auth_event(
        "matrix", "allow", user=principal.user_id, reason="class_matrix", target=class_id
    )
    return ClassMatrixResponse(
        class_id=report.class_id,
        days=report.days,
        start_date=report.start_date,
        end_date=report.end_date,
        nodes=[
            MatrixNodeView(node_ref=node_ref, title=title)
            for node_ref, title in report.nodes
        ],
        students=[
            MatrixStudentView(
                student_id=student.student_id,
                display_name=student.display_name,
                cells=[
                    MatrixCellView(
                        node_ref=cell.node_ref,
                        hints=cell.hints,
                        failed=cell.failed,
                        completed=cell.completed,
                        submissions=cell.submissions,
                    )
                    for cell in student.cells
                ],
            )
            for student in report.students
        ],
    )
