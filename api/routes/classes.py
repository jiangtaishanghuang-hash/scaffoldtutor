from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Path

from api.auth import store
from api.auth.audit import log_auth_event
from api.auth.dependencies import require_teacher
from api.auth.errors import class_not_found, validation_error
from api.auth.models import Principal
from api.auth.schemas import (
    ClassDetail,
    ClassDetailResponse,
    ClassInfo,
    ClassListResponse,
    StudentInfo,
    StudentListResponse,
)

router = APIRouter(prefix="/api/classes", tags=["classes"])

ClassId = Annotated[str, Path(min_length=1, max_length=64)]


def _validate_class_id(class_id: str) -> str:
    stripped = class_id.strip()
    if not stripped:
        raise validation_error("class_id: must not be blank")
    return stripped


def _deny_class(principal: Principal, class_id: str) -> None:
    log_auth_event(
        "scope",
        "deny",
        user=principal.user_id,
        reason="class_not_found",
        target=class_id,
    )
    raise class_not_found()


@router.get("", response_model=ClassListResponse)
def list_classes(
    principal: Principal = Depends(require_teacher),
) -> ClassListResponse:
    rows = store.list_classes_by_teacher(principal.user_id)
    return ClassListResponse(
        classes=[
            ClassInfo(class_id=row.class_id, name=row.name) for row in rows
        ]
    )


@router.get("/{class_id}", response_model=ClassDetailResponse)
def get_class(
    class_id: ClassId,
    principal: Principal = Depends(require_teacher),
) -> ClassDetailResponse:
    normalized = _validate_class_id(class_id)
    row = store.get_class_for_teacher(normalized, principal.user_id)
    if row is None:
        _deny_class(principal, normalized)
    return ClassDetailResponse(
        class_=ClassDetail(
            class_id=row.class_id,
            name=row.name,
            teacher_id=row.teacher_id,
        )
    )


@router.get("/{class_id}/students", response_model=StudentListResponse)
def list_class_students(
    class_id: ClassId,
    principal: Principal = Depends(require_teacher),
) -> StudentListResponse:
    normalized = _validate_class_id(class_id)
    if store.get_class_for_teacher(normalized, principal.user_id) is None:
        _deny_class(principal, normalized)
    students = store.list_students(normalized)
    return StudentListResponse(
        students=[
            StudentInfo(
                user_id=row.user_id,
                username=row.username,
                display_name=row.display_name,
            )
            for row in students
        ]
    )