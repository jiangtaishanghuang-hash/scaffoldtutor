from __future__ import annotations

import sqlite3
from dataclasses import asdict
from typing import Annotated

from fastapi import APIRouter, Depends, Path, Query

from api.auth.audit import log_auth_event
from api.auth.dependencies import require_teacher
from api.auth.models import Principal
from api.auth.scope import turn_scope
from api.db import get_connection
from api.errors import ApiError
from api.schemas import (
    DiffDependency,
    DiffNodeItem,
    DiffNodeModified,
    PlanDiffDependencies,
    PlanDiffNodes,
    PlanDiffResponse,
    PlanVersionCreateRequest,
    PlanVersionListResponse,
    PlanVersionRollbackRequest,
    PlanVersionView as PlanVersionViewSchema,
)
from plan_version import service
from plan_version.errors import PlanVersionError, TurnAbsentError

router = APIRouter(prefix="/api/turns", tags=["plan-versions"])

TURN_NOT_FOUND_MESSAGE = "turn not found"


def _view_model(view: object) -> PlanVersionViewSchema:
    return PlanVersionViewSchema.model_validate(asdict(view))  # type: ignore[arg-type]


def _api_error(exc: PlanVersionError) -> ApiError:
    return ApiError(exc.http_status, exc.code.value, exc.message)


def _log_scope_miss(principal: Principal, turn_id: str) -> None:
    exists = False
    try:
        conn = get_connection()
        try:
            exists = (
                conn.execute(
                    "SELECT 1 FROM turns WHERE turn_id = ?", (turn_id,)
                ).fetchone()
                is not None
            )
        finally:
            conn.close()
    except sqlite3.Error:
        exists = False
    log_auth_event(
        "scope",
        "deny" if exists else "miss",
        user=principal.user_id,
        reason="scope_denied" if exists else "not_found",
        target=turn_id,
    )
    raise ApiError(404, "TURN_NOT_FOUND", TURN_NOT_FOUND_MESSAGE)


def _require_scoped(
    conn: sqlite3.Connection, turn_id: str, principal: Principal
) -> None:
    clause = turn_scope(principal)
    row = service.load_scoped_turn(
        conn, turn_id, clause.sql_fragment, clause.params
    )
    if row is None:
        _log_scope_miss(principal, turn_id)


@router.get(
    "/{turn_id}/plan-versions", response_model=PlanVersionListResponse
)
def list_plan_versions(
    turn_id: str,
    principal: Principal = Depends(require_teacher),
) -> PlanVersionListResponse:
    try:
        conn = get_connection()
        try:
            _require_scoped(conn, turn_id, principal)
            data = service.list_versions(conn, turn_id)
        finally:
            conn.close()
    except sqlite3.Error as exc:  # pragma: no cover - 防御性
        raise ApiError(503, "STORAGE_UNAVAILABLE", "storage read failed") from exc
    return PlanVersionListResponse.model_validate(data)


@router.post(
    "/{turn_id}/plan-versions",
    status_code=201,
    response_model=PlanVersionViewSchema,
)
def create_plan_version(
    turn_id: str,
    payload: PlanVersionCreateRequest,
    principal: Principal = Depends(require_teacher),
) -> PlanVersionViewSchema:
    clause = turn_scope(principal)
    conn = get_connection()
    try:
        view = service.create_version(
            conn,
            turn_id=turn_id,
            mode=payload.mode,
            plan=payload.plan,
            reason=payload.reason,
            actor=principal.user_id,
            scope_sql=clause.sql_fragment,
            scope_params=clause.params,
        )
    except TurnAbsentError:
        _log_scope_miss(principal, turn_id)
    except PlanVersionError as exc:
        raise _api_error(exc) from exc
    except sqlite3.Error as exc:
        raise ApiError(
            503, "STORAGE_UNAVAILABLE", "storage write failed"
        ) from exc
    finally:
        conn.close()
    log_auth_event(
        "plan_version",
        "allow",
        user=principal.user_id,
        reason=f"create:{payload.mode}",
        target=turn_id,
    )
    return _view_model(view)


@router.post(
    "/{turn_id}/plan-versions/{version}/rollback",
    status_code=201,
    response_model=PlanVersionViewSchema,
)
def rollback_plan_version(
    turn_id: str,
    version: Annotated[int, Path(ge=1)],
    payload: PlanVersionRollbackRequest,
    principal: Principal = Depends(require_teacher),
) -> PlanVersionViewSchema:
    clause = turn_scope(principal)
    conn = get_connection()
    try:
        view = service.rollback(
            conn,
            turn_id=turn_id,
            target_version=version,
            reason=payload.reason,
            actor=principal.user_id,
            scope_sql=clause.sql_fragment,
            scope_params=clause.params,
        )
    except TurnAbsentError:
        _log_scope_miss(principal, turn_id)
    except PlanVersionError as exc:
        raise _api_error(exc) from exc
    except sqlite3.Error as exc:
        raise ApiError(
            503, "STORAGE_UNAVAILABLE", "storage write failed"
        ) from exc
    finally:
        conn.close()
    log_auth_event(
        "plan_version",
        "allow",
        user=principal.user_id,
        reason=f"rollback:{version}",
        target=turn_id,
    )
    return _view_model(view)


@router.get(
    "/{turn_id}/plan-versions/compare", response_model=PlanDiffResponse
)
def compare_plan_versions(
    turn_id: str,
    from_version: Annotated[int, Query(ge=1)],
    to_version: Annotated[int, Query(ge=1)],
    principal: Principal = Depends(require_teacher),
) -> PlanDiffResponse:
    try:
        conn = get_connection()
        try:
            _require_scoped(conn, turn_id, principal)
            data = service.compare(conn, turn_id, from_version, to_version)
        finally:
            conn.close()
    except TurnAbsentError:
        _log_scope_miss(principal, turn_id)
    except PlanVersionError as exc:
        raise _api_error(exc) from exc
    except sqlite3.Error as exc:
        raise ApiError(503, "STORAGE_UNAVAILABLE", "storage read failed") from exc

    return PlanDiffResponse(
        turn_id=str(data["turn_id"]),
        from_version=int(data["from_version"]),
        to_version=int(data["to_version"]),
        available=bool(data["available"]),
        from_content_state=str(data["from_content_state"]),
        to_content_state=str(data["to_content_state"]),
        nodes=PlanDiffNodes(
            added=[
                DiffNodeItem.model_validate(item)
                for item in data["node_added"]  # type: ignore[union-attr]
            ],
            removed=[
                DiffNodeItem.model_validate(item)
                for item in data["node_removed"]  # type: ignore[union-attr]
            ],
            modified=[
                DiffNodeModified.model_validate(item)
                for item in data["node_modified"]  # type: ignore[union-attr]
            ],
        ),
        dependencies=PlanDiffDependencies(
            added=[
                DiffDependency.model_validate(item)
                for item in data["dependency_added"]  # type: ignore[union-attr]
            ],
            removed=[
                DiffDependency.model_validate(item)
                for item in data["dependency_removed"]  # type: ignore[union-attr]
            ],
        ),
        summary={
            str(key): int(value)
            for key, value in dict(data["summary"]).items()  # type: ignore[arg-type]
        },
    )