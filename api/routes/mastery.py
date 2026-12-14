"""KP 过关判定接口：学生作答、读状态；教师只读本班状态。"""

from __future__ import annotations

import sqlite3
from typing import Annotated

from fastapi import APIRouter, Depends, Path

from api.auth.dependencies import get_principal, require_student
from api.auth.models import Principal, Role
from api.db import get_connection
from api.errors import ApiError
from api.schemas import MasteryCheckRequest, MasteryStateResponse
from mastery import service

router = APIRouter(prefix="/api/turns", tags=["mastery"])

TurnId = Annotated[str, Path(min_length=1, max_length=64)]
OrderNo = Annotated[int, Path(ge=1, le=200)]


def _api_error(exc: service.MasteryError) -> ApiError:
    return ApiError(exc.status_code, exc.code, exc.message)


def _authorized(conn: sqlite3.Connection, turn_id: str, principal: Principal) -> None:
    if principal.role is Role.STUDENT:
        row = conn.execute(
            "SELECT 1 FROM turns WHERE turn_id = ? AND student_id = ?",
            (turn_id, principal.user_id),
        ).fetchone()
    else:
        row = conn.execute(
            "SELECT 1 FROM turns t "
            "JOIN accounts a ON a.user_id = t.student_id "
            "JOIN classes c ON c.class_id = a.class_id "
            "WHERE t.turn_id = ? AND c.teacher_id = ?",
            (turn_id, principal.user_id),
        ).fetchone()
    if row is None:
        raise ApiError(404, "TURN_NOT_FOUND", "turn not found")


@router.get("/{turn_id}/steps/{order_no}/mastery", response_model=MasteryStateResponse)
def get_mastery(
    turn_id: TurnId,
    order_no: OrderNo,
    principal: Principal = Depends(get_principal),
) -> MasteryStateResponse:
    conn = get_connection()
    try:
        _authorized(conn, turn_id, principal)
        state = service.get_state(conn, turn_id, order_no)
    except service.MasteryError as exc:
        raise _api_error(exc) from exc
    except sqlite3.Error as exc:
        raise ApiError(503, "STORAGE_UNAVAILABLE", "mastery unreadable") from exc
    finally:
        conn.close()
    return MasteryStateResponse(**state)


@router.post(
    "/{turn_id}/steps/{order_no}/mastery/check",
    response_model=MasteryStateResponse,
)
def check_mastery(
    turn_id: TurnId,
    order_no: OrderNo,
    payload: MasteryCheckRequest,
    principal: Principal = Depends(require_student),
) -> MasteryStateResponse:
    conn = get_connection()
    try:
        _authorized(conn, turn_id, principal)
        with conn:
            state = service.check(
                conn, turn_id=turn_id, order_no=order_no, answers=payload.answers
            )
    except service.MasteryError as exc:
        raise _api_error(exc) from exc
    except sqlite3.Error as exc:
        raise ApiError(503, "STORAGE_UNAVAILABLE", "mastery write failed") from exc
    finally:
        conn.close()
    return MasteryStateResponse(**state)
