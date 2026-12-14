"""前测/自评端点：学生提交答案，后端判定后回显；教师可读本班。

判定与落库都在 `assessments.service`，这里只做鉴权、事务和视图转换。
"""

from __future__ import annotations

import sqlite3
from typing import Annotated

from fastapi import APIRouter, Depends, Path, Query

from api.auth.dependencies import get_principal, require_student
from api.auth.models import Principal, Role
from api.db import get_connection
from api.errors import ApiError
from api.schemas import (
    AssessmentFormNode,
    AssessmentFormQuestion,
    AssessmentFormResponse,
    AssessmentJudgementView,
    AssessmentListResponse,
    AssessmentQuestionView,
    AssessmentSubmitRequest,
    AssessmentSubmitResponse,
    AssessmentView,
)
from assessments import rules as rules_module
from assessments import service
from assessments.errors import AssessmentError
from assessments.models import AssessmentRow, Judgement

router = APIRouter(prefix="/api/turns", tags=["assessments"])
form_router = APIRouter(prefix="/api/path", tags=["assessments"])

TurnId = Annotated[str, Path(min_length=1, max_length=64)]
TurnIdQuery = Annotated[str | None, Query(min_length=1, max_length=64)]


def _api_error(exc: AssessmentError) -> ApiError:
    return ApiError(exc.status_code, str(exc.code), exc.message)


def _view(row: AssessmentRow) -> AssessmentView:
    return AssessmentView(
        assessment_id=row.assessment_id,
        node_ref=row.node_ref,
        level=str(row.level),
        correct_count=row.correct_count,
        total_count=row.total_count,
        created_at=row.created_at,
    )


def _judgement_view(judgement: Judgement) -> AssessmentJudgementView:
    return AssessmentJudgementView(
        node_ref=judgement.node_ref,
        level=str(judgement.level),
        correct=judgement.correct,
        total=judgement.total,
        questions=[
            AssessmentQuestionView(
                question_id=item.question_id,
                answer=item.answer,
                expected=item.expected,
                verdict=item.verdict,
            )
            for item in judgement.questions
        ],
    )


@router.post(
    "/{turn_id}/assessments",
    response_model=AssessmentSubmitResponse,
    status_code=201,
)
def submit_assessment(
    turn_id: TurnId,
    payload: AssessmentSubmitRequest,
    principal: Principal = Depends(require_student),
) -> AssessmentSubmitResponse:
    conn = get_connection()
    try:
        conn.execute("BEGIN IMMEDIATE")
        judgements, rows = service.record_assessment(
            conn,
            turn_id=turn_id,
            student_id=principal.user_id,
            answers=payload.answers,
        )
        conn.commit()
    except AssessmentError as exc:
        conn.rollback()
        raise _api_error(exc) from exc
    except sqlite3.Error as exc:
        conn.rollback()
        raise ApiError(503, "STORAGE_UNAVAILABLE", "assessments unavailable") from exc
    finally:
        conn.close()
    return AssessmentSubmitResponse(
        items=[_view(row) for row in rows],
        judgements=[_judgement_view(item) for item in judgements],
    )


@router.get("/{turn_id}/assessments", response_model=AssessmentListResponse)
def list_assessments(
    turn_id: TurnId,
    principal: Principal = Depends(get_principal),
) -> AssessmentListResponse:
    conn = get_connection()
    try:
        if principal.role is Role.STUDENT:
            rows = service.list_for_student(
                conn, turn_id=turn_id, student_id=principal.user_id
            )
        elif principal.role is Role.TEACHER:
            rows = service.list_for_teacher(
                conn, turn_id=turn_id, teacher_id=principal.user_id
            )
        else:  # pragma: no cover - Role 目前只有两种
            raise ApiError(403, "FORBIDDEN", "role not allowed")
    except AssessmentError as exc:
        raise _api_error(exc) from exc
    finally:
        conn.close()
    items = [_view(row) for row in rows]
    return AssessmentListResponse(items=items, total=len(items))


@form_router.get("/assessment", response_model=AssessmentFormResponse)
def get_assessment_form(
    turn_id: TurnIdQuery = None,
    principal: Principal = Depends(get_principal),
) -> AssessmentFormResponse:
    """前测表单：题目与课程结构由后端下发，前端不硬编码题库。

    传 `turn_id` 时只返回当前计划节点覆盖的题；不传时返回全课程题
    （计划生成前的“先说起点”场景）。
    """
    try:
        rules = rules_module.load_rules()
    except rules_module.RulesError as exc:
        raise ApiError(503, "STORAGE_UNAVAILABLE", f"path rules unreadable: {exc}") from exc

    plan_refs: set[str] | None = None
    if turn_id:
        conn = get_connection()
        try:
            if principal.role is Role.STUDENT:
                service._owned_turn(conn, turn_id, principal.user_id)
            elif principal.role is Role.TEACHER:
                service._class_turn(conn, turn_id, principal.user_id)
            plan_refs = service.plan_node_refs(conn, turn_id)
        except AssessmentError as exc:
            raise _api_error(exc) from exc
        finally:
            conn.close()

    nodes = [
        AssessmentFormNode(
            ref=node.ref,
            title=node.title,
            prerequisites=list(node.prerequisites),
        )
        for node in rules.nodes
        if plan_refs is None or not plan_refs or node.ref in plan_refs
    ]
    questions = [
        AssessmentFormQuestion(
            id=question.id,
            node_ref=question.node_ref,
            prompt=question.prompt,
            options=dict(question.options),
        )
        for question in rules.questions
        if plan_refs is None or not plan_refs or question.node_ref in plan_refs
    ]
    return AssessmentFormResponse(
        course_id=rules.course_id,
        course_title=rules.course_title,
        nodes=nodes,
        questions=questions,
    )
