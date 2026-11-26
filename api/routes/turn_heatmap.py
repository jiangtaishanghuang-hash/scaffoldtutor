"""回合卡点热力图与节点下钻（T25）：只读端点。

鉴权：仅教师（require_teacher）；回合可见范围复用 turn_scope；
越权与不存在统一 404 双盲（响应逐字段一致）。
"""

from __future__ import annotations

import sqlite3
from contextlib import closing
from typing import Annotated

from fastapi import APIRouter, Depends, Path, Query, Response

from api.auth.audit import log_auth_event
from api.auth.dependencies import require_teacher
from api.auth.models import Principal
from api.auth.scope import turn_scope
from api.db import get_connection
from api.errors import ApiError
from api.heatmap.service import (
    DrilldownResult,
    HeatmapAggregate,
    aggregate_turn_heatmap,
    list_node_events,
)
from api.heatmap.stages import HeatmapStage
from api.schemas import (
    TurnHeatmapDrilldownResponse,
    TurnHeatmapEventItem,
    TurnHeatmapGroup,
    TurnHeatmapResponse,
    TurnHeatmapTopNode,
)

router = APIRouter(prefix="/api/turns", tags=["turns_heatmap"])

TurnId = Annotated[str, Path(min_length=1, max_length=64)]
NodeRef = Annotated[str, Path(min_length=1, max_length=128)]

_MAX_DRILLDOWN_LIMIT = 200
_DEFAULT_DRILLDOWN_LIMIT = 50


def _fetch_turn_row(
    turn_id: str, principal: Principal
) -> sqlite3.Row | None:
    clause = turn_scope(principal)
    sql = (
        "SELECT t.turn_id FROM turns t WHERE t.turn_id = ?"
        f" AND {clause.sql_fragment}"
    )
    try:
        with closing(get_connection()) as conn:
            return conn.execute(sql, (turn_id, *clause.params)).fetchone()
    except sqlite3.Error as exc:
        raise ApiError(503, "STORAGE_UNAVAILABLE", "storage read failed") from exc


def _log_turn_miss(turn_id: str, principal: Principal) -> None:
    exists = False
    try:
        with closing(get_connection()) as conn:
            exists = (
                conn.execute(
                    "SELECT 1 FROM turns WHERE turn_id = ?", (turn_id,)
                ).fetchone()
                is not None
            )
    except sqlite3.Error:
        exists = False
    log_auth_event(
        "scope",
        "deny" if exists else "miss",
        user=principal.user_id,
        reason="scope_denied" if exists else "not_found",
        target=turn_id,
    )


def _no_store(response: Response) -> None:
    response.headers["Cache-Control"] = "no-store"


@router.get("/{turn_id}/heatmap", response_model=TurnHeatmapResponse)
def get_turn_heatmap(
    turn_id: TurnId,
    response: Response,
    principal: Principal = Depends(require_teacher),
) -> TurnHeatmapResponse:
    normalized = turn_id.strip()
    if _fetch_turn_row(normalized, principal) is None:
        _log_turn_miss(normalized, principal)
        raise ApiError(404, "TURN_NOT_FOUND", "turn not found")

    _no_store(response)
    agg = _aggregate(normalized)
    return TurnHeatmapResponse(
        turn_id=normalized,
        skipped=agg.skipped,
        groups=[
            TurnHeatmapGroup(
                node_ref=group.node_ref,
                stage=group.stage,
                hint_count=group.hint_count,
                failed_count=group.failed_count,
                rejected_count=group.rejected_count,
                total=group.total,
            )
            for group in agg.groups
        ],
        top=[
            TurnHeatmapTopNode(node_ref=node.node_ref, density=node.density)
            for node in agg.top
        ],
    )


@router.get(
    "/{turn_id}/heatmap/{node_ref}",
    response_model=TurnHeatmapDrilldownResponse,
)
def get_turn_heatmap_drilldown(
    turn_id: TurnId,
    node_ref: NodeRef,
    response: Response,
    stage: Annotated[HeatmapStage | None, Query()] = None,
    limit: Annotated[int, Query(ge=1)] = _DEFAULT_DRILLDOWN_LIMIT,
    principal: Principal = Depends(require_teacher),
) -> TurnHeatmapDrilldownResponse:
    normalized_turn = turn_id.strip()
    normalized_node = node_ref.strip()
    if _fetch_turn_row(normalized_turn, principal) is None:
        _log_turn_miss(normalized_turn, principal)
        raise ApiError(404, "TURN_NOT_FOUND", "turn not found")

    _no_store(response)
    result = _drilldown(
        normalized_turn, normalized_node, stage=stage, limit=limit
    )
    return TurnHeatmapDrilldownResponse(
        turn_id=normalized_turn,
        node_ref=normalized_node,
        stage=stage,
        total=result.total,
        truncated=result.truncated,
        items=[
            TurnHeatmapEventItem(
                event_id=item.event_id,
                seq=item.seq,
                type=item.type,
                stage=item.stage,
                created_at=item.created_at,
                hint_level=item.hint_level,
                failed_reason=item.failed_reason,
                attempt=item.attempt,
            )
            for item in result.items
        ],
    )


def _aggregate(turn_id: str) -> HeatmapAggregate:
    try:
        with closing(get_connection()) as conn:
            return aggregate_turn_heatmap(conn, turn_id)
    except sqlite3.Error as exc:
        raise ApiError(503, "STORAGE_UNAVAILABLE", "storage read failed") from exc


def _drilldown(
    turn_id: str,
    node_ref: str,
    *,
    stage: HeatmapStage | None,
    limit: int,
) -> DrilldownResult:
    effective_limit = min(limit, _MAX_DRILLDOWN_LIMIT)
    try:
        with closing(get_connection()) as conn:
            return list_node_events(
                conn, turn_id, node_ref, stage=stage, limit=effective_limit
            )
    except sqlite3.Error as exc:
        raise ApiError(503, "STORAGE_UNAVAILABLE", "storage read failed") from exc