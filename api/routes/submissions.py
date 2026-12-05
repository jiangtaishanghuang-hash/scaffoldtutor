"""学生提交物：学生写，教师读；正文进 submissions 表，事件只留引用。"""

from __future__ import annotations

import sqlite3
from typing import Annotated

from fastapi import APIRouter, Depends, Path

from api.db import get_connection
from api.errors import ApiError
from api.schemas import SubmissionCreateRequest, SubmissionListResponse, SubmissionView
from api.auth.dependencies import get_principal, require_student
from api.auth.models import Principal, Role
from submissions import service
from submissions.errors import SubmissionError
from submissions.models import SubmissionRow

router = APIRouter(prefix="/api/turns", tags=["submissions"])

TurnId = Annotated[str, Path(min_length=1, max_length=64)]


def _api_error(exc: SubmissionError) -> ApiError:
    return ApiError(exc.status_code, str(exc.code), exc.message)


def _view(row: SubmissionRow) -> SubmissionView:
    return SubmissionView(
        submission_id=row.submission_id,
        turn_id=row.turn_id,
        node_ref=row.node_ref,
        char_count=row.char_count,
        content=row.content,
        created_at=row.created_at,
        supersedes_id=row.supersedes_id,
        revision_no=row.revision_no,
    )


@router.post(
    "/{turn_id}/submissions",
    response_model=SubmissionView,
    status_code=201,
)
def create_submission(
    turn_id: TurnId,
    payload: SubmissionCreateRequest,
    principal: Principal = Depends(require_student),
) -> SubmissionView:
    conn = get_connection()
    try:
        conn.execute("BEGIN IMMEDIATE")
        row = service.record_submission(
            conn,
            turn_id=turn_id,
            student_id=principal.user_id,
            content=payload.content,
            node_ref=payload.node_ref,
            supersedes_id=payload.supersedes_id,
        )
        conn.commit()
    except SubmissionError as exc:
        conn.rollback()
        raise _api_error(exc) from exc
    except sqlite3.Error as exc:
        conn.rollback()
        raise ApiError(503, "STORAGE_UNAVAILABLE", "submissions unavailable") from exc
    finally:
        conn.close()
    return _view(row)


@router.get("/{turn_id}/submissions", response_model=SubmissionListResponse)
def list_submissions(
    turn_id: TurnId,
    principal: Principal = Depends(get_principal),
) -> SubmissionListResponse:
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
    except SubmissionError as exc:
        raise _api_error(exc) from exc
    finally:
        conn.close()
    items = [_view(row) for row in rows]
    return SubmissionListResponse(items=items, total=len(items))
