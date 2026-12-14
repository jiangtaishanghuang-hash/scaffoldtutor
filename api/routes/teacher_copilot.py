"""教师端 AI 助手端点：班级周报分析、卡点干预、备课单。只读生成。"""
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
from api.schemas import (
    ClassReportAIAnalysisResponse,
    CopilotFocusNode,
    CopilotFocusStudent,
    InterventionAIResponse,
    InterventionHintLevel,
    InterventionStatusCount,
    InterventionStudent,
    LessonDraftResponse,
)
from api.teacher_copilot import (
    CopilotError,
    generate_class_report_ai,
    generate_intervention_ai,
    generate_lesson_draft,
)
from reports.class_report import DEFAULT_REPORT_DAYS, MAX_REPORT_DAYS

router = APIRouter(prefix="/api/classes", tags=["reports"])

ClassId = Annotated[str, Path(min_length=1, max_length=64)]
NodeRef = Annotated[str, Path(min_length=1, max_length=80)]


def _owns_class(conn: sqlite3.Connection, class_id: str, teacher_id: str) -> bool:
    row = conn.execute(
        "SELECT 1 FROM classes WHERE class_id = ? AND teacher_id = ?",
        (class_id, teacher_id),
    ).fetchone()
    return row is not None


def _guard(conn: sqlite3.Connection, class_id: str, principal: Principal) -> None:
    if not _owns_class(conn, class_id, principal.user_id):
        log_auth_event(
            "scope",
            "deny",
            user=principal.user_id,
            reason="class_not_found",
            target=class_id,
        )
        raise class_not_found()


@router.get(
    "/{class_id}/report/ai",
    response_model=ClassReportAIAnalysisResponse,
)
def class_report_ai(
    class_id: ClassId,
    days: Annotated[int, Query(ge=1, le=MAX_REPORT_DAYS)] = DEFAULT_REPORT_DAYS,
    principal: Principal = Depends(require_teacher),
) -> ClassReportAIAnalysisResponse:
    """基于班级周报计数生成 AI 分析；模型失败时明确返回 source=rule。"""
    with closing(get_connection()) as conn:
        _guard(conn, class_id, principal)
        result = generate_class_report_ai(conn, class_id=class_id, days=days)

    log_auth_event(
        "report", "allow", user=principal.user_id, reason="class_report_ai", target=class_id
    )
    return ClassReportAIAnalysisResponse(
        class_id=result.class_id,
        days=result.days,
        source=result.source,
        model_id=result.model_id,
        summary=result.summary,
        findings=result.findings,
        actions=result.actions,
        focus_students=[CopilotFocusStudent(**item) for item in result.focus_students],
        focus_nodes=[CopilotFocusNode(**item) for item in result.focus_nodes],
        generated_at=result.generated_at,
    )


@router.get(
    "/{class_id}/intervention/{node_ref}",
    response_model=InterventionAIResponse,
)
def class_intervention_ai(
    class_id: ClassId,
    node_ref: NodeRef,
    principal: Principal = Depends(require_teacher),
) -> InterventionAIResponse:
    """某知识点的提示特征分布 + 课堂干预建议。"""
    try:
        with closing(get_connection()) as conn:
            _guard(conn, class_id, principal)
            result = generate_intervention_ai(conn, class_id=class_id, node_ref=node_ref)
    except CopilotError as exc:
        raise class_not_found() from exc

    log_auth_event(
        "report",
        "allow",
        user=principal.user_id,
        reason="class_intervention_ai",
        target=class_id,
    )
    return InterventionAIResponse(
        class_id=result.class_id,
        node_ref=result.node_ref,
        title=result.title,
        source=result.source,
        model_id=result.model_id,
        summary=result.summary,
        hint_levels=[InterventionHintLevel(**item) for item in result.hint_levels],
        status_counts=[InterventionStatusCount(**item) for item in result.status_counts],
        student_count=result.student_count,
        students=[InterventionStudent(**item) for item in result.students],
        actions=result.actions,
        generated_at=result.generated_at,
    )


@router.get(
    "/{class_id}/lesson-draft",
    response_model=LessonDraftResponse,
)
def class_lesson_draft(
    class_id: ClassId,
    topic: Annotated[str, Query(min_length=1, max_length=120)] = "下一节课",
    principal: Principal = Depends(require_teacher),
) -> LessonDraftResponse:
    """基于班级当前计划与卡点生成可编辑备课单。"""
    with closing(get_connection()) as conn:
        _guard(conn, class_id, principal)
        result = generate_lesson_draft(conn, class_id=class_id, topic=topic)

    log_auth_event(
        "report",
        "allow",
        user=principal.user_id,
        reason="class_lesson_draft",
        target=class_id,
    )
    return LessonDraftResponse(
        class_id=result.class_id,
        topic=result.topic,
        source=result.source,
        model_id=result.model_id,
        class_summary=result.class_summary,
        objectives=result.objectives,
        key_points=result.key_points,
        questions=result.questions,
        differentiation=result.differentiation,
        exit_ticket=result.exit_ticket,
        evidence=result.evidence,
        generated_at=result.generated_at,
    )
