"""提示阶梯与闸门端点（T12）。

学生侧只暴露两个动作：要提示、交思考。两道都走 `require_student`，
回合归属由 `gate.service` 在 SQL 里按 `student_id` 过滤（越权 = 404 双盲）。
"""

from __future__ import annotations

import logging
import sqlite3
from typing import Annotated

from fastapi import APIRouter, Depends, Path

from api.auth.audit import log_auth_event
from api.auth.dependencies import require_student
from api.auth.models import Principal
from api.db import get_connection
from api.errors import ApiError
from api.schemas import (
    GateSubmitRequest,
    GateSubmitResponse,
    HintGateView,
    HintRequest,
    HintResponse,
)
from gate import service as hint_service
from gate.errors import HintError
from gate.models import GateView

router = APIRouter(prefix="/api/turns", tags=["hints"])

logger = logging.getLogger(__name__)

TurnId = Annotated[str, Path(min_length=1, max_length=64)]
GateId = Annotated[str, Path(min_length=1, max_length=64)]


def _api_error(exc: HintError) -> ApiError:
    return ApiError(exc.status_code, str(exc.code), exc.message)


def _gate_view(view: GateView | None) -> HintGateView | None:
    if view is None:
        return None
    return HintGateView(
        gate_id=view.gate_id,
        checklist=list(view.checklist),
        created_at=view.created_at,
    )


@router.post("/{turn_id}/hints", response_model=HintResponse)
def request_hint(
    turn_id: TurnId,
    body: HintRequest,
    principal: Principal = Depends(require_student),
) -> HintResponse:
    conn = get_connection()
    try:
        conn.execute("BEGIN IMMEDIATE")
        try:
            outcome = hint_service.request_hint(
                conn,
                turn_id=turn_id,
                student_id=principal.user_id,
                node_ref=body.node_ref,
            )
            conn.execute("COMMIT")
        except BaseException:
            if conn.in_transaction:
                conn.execute("ROLLBACK")
            raise
    except HintError as exc:
        raise _api_error(exc) from exc
    except sqlite3.Error as exc:
        raise ApiError(503, "STORAGE_UNAVAILABLE", "storage write failed") from exc
    finally:
        conn.close()

    log_auth_event(
        "hint",
        "allow",
        user=principal.user_id,
        reason=f"level_{outcome.level}",
        target=turn_id,
    )
    logger.info(
        "hint turn_id=%s level=%s fallback=%s gate=%s",
        turn_id,
        outcome.level,
        outcome.fallback_used,
        "yes" if outcome.gate is not None else "no",
    )
    return HintResponse(
        level=outcome.level,
        text=outcome.text,
        hints_remaining=outcome.hints_remaining,
        fallback_used=outcome.fallback_used,
        rejected_reason=outcome.rejected_reason,
        gate=_gate_view(outcome.gate),
    )


@router.post(
    "/{turn_id}/gates/{gate_id}/submit",
    response_model=GateSubmitResponse,
)
def submit_gate(
    turn_id: TurnId,
    gate_id: GateId,
    body: GateSubmitRequest,
    principal: Principal = Depends(require_student),
) -> GateSubmitResponse:
    conn = get_connection()
    try:
        conn.execute("BEGIN IMMEDIATE")
        try:
            submission = hint_service.submit_reflection(
                conn,
                turn_id=turn_id,
                student_id=principal.user_id,
                gate_id=gate_id,
                reflection=body.reflection,
            )
            conn.execute("COMMIT")
        except BaseException:
            if conn.in_transaction:
                conn.execute("ROLLBACK")
            raise
    except HintError as exc:
        raise _api_error(exc) from exc
    except sqlite3.Error as exc:
        raise ApiError(503, "STORAGE_UNAVAILABLE", "storage write failed") from exc
    finally:
        conn.close()

    log_auth_event(
        "gate",
        "allow",
        user=principal.user_id,
        reason="reflection_submitted",
        target=turn_id,
    )
    return GateSubmitResponse(
        gate_id=submission.gate_id,
        state=submission.state,
        submitted_at=submission.submitted_at,
        next_hint_level=submission.next_hint_level,
    )
