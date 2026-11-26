"""回合卡点热力图聚合与节点下钻（纯只读领域服务）。

聚合与下钻都只读 events 事实表：不写库、不做鉴权（鉴权在路由层）、
不返回载荷原文。载荷缺 node_ref / 不可解析时计入跳过数并抽样告警。
"""

from __future__ import annotations

import json
import logging
import sqlite3
import time
from dataclasses import dataclass, field

from api.heatmap.stages import (
    EVENT_TO_STAGE,
    HEATMAP_EVENT_TYPES,
    STAGE_TO_EVENT_TYPES,
    HeatmapStage,
)
from scheduler.enums import TurnEvent

logger = logging.getLogger(__name__)

# Top 3 并列时的阶段稳定顺序（hint < practice < gate）
_STAGE_ORDER: dict[HeatmapStage, int] = {
    HeatmapStage.HINT: 0,
    HeatmapStage.PRACTICE: 1,
    HeatmapStage.GATE: 2,
}

# 下钻白名单投影：每种事件类型只取一个载荷字段
_PROJECTION_FIELDS: dict[TurnEvent, str] = {
    TurnEvent.HINT_SHOWN: "hint_level",
    TurnEvent.STEP_FAILED: "failed_reason",
    TurnEvent.GATE_REJECTED: "attempt",
}
_PROJECTION_KEYS: dict[TurnEvent, str] = {
    TurnEvent.HINT_SHOWN: "level",
    TurnEvent.STEP_FAILED: "reason_code",
    TurnEvent.GATE_REJECTED: "attempt",
}

# 跳过告警最多给几个示例 seq
_SKIPPED_SAMPLE_LIMIT = 5


@dataclass(frozen=True, slots=True)
class HeatmapGroup:
    node_ref: str
    stage: HeatmapStage
    hint_count: int
    failed_count: int
    rejected_count: int
    total: int


@dataclass(frozen=True, slots=True)
class HeatmapTopNode:
    node_ref: str
    density: int


@dataclass(frozen=True, slots=True)
class HeatmapAggregate:
    groups: list[HeatmapGroup] = field(default_factory=list)
    top: list[HeatmapTopNode] = field(default_factory=list)
    skipped: int = 0


@dataclass(frozen=True, slots=True)
class DrilldownItem:
    event_id: str
    seq: int
    type: str
    stage: HeatmapStage
    created_at: str
    hint_level: int | None
    failed_reason: str | None
    attempt: int | None


@dataclass(frozen=True, slots=True)
class DrilldownResult:
    items: list[DrilldownItem] = field(default_factory=list)
    total: int = 0
    truncated: bool = False


def _type_placeholders() -> str:
    return ", ".join("?" for _ in HEATMAP_EVENT_TYPES)


def aggregate_turn_heatmap(
    conn: sqlite3.Connection, turn_id: str
) -> HeatmapAggregate:
    """按 (type, node_ref) 分组计数并展开为 (node_ref, stage) 分组。

    命中 idx_events_turn_type_created（WHERE turn_id = ? AND type IN (...)
    是复合索引前缀），扫描量 = 单回合事件数，与全库总量无关。
    """
    started = time.perf_counter()
    rows = conn.execute(
        f"SELECT type, "
        f"json_extract(payload, '$.node_ref') AS node_ref, "
        f"COUNT(*) AS cnt "
        f"FROM events "
        f"WHERE turn_id = ? AND type IN ({_type_placeholders()}) "
        f"GROUP BY type, node_ref",
        (turn_id, *sorted(HEATMAP_EVENT_TYPES)),
    ).fetchall()

    counts: dict[tuple[str, HeatmapStage], dict[str, int]] = {}
    node_density: dict[str, int] = {}
    skipped = 0
    skipped_seq_samples: list[int] = []

    for row in rows:
        cnt = int(row["cnt"])
        node_ref = row["node_ref"]
        if node_ref is None or not str(node_ref).strip():
            skipped += cnt
            continue
        node_ref = str(node_ref).strip()
        event = TurnEvent(row["type"])
        stage = EVENT_TO_STAGE[event]
        key = (node_ref, stage)
        cell = counts.setdefault(
            key, {"hint": 0, "failed": 0, "rejected": 0, "total": 0}
        )
        if event is TurnEvent.HINT_SHOWN:
            cell["hint"] += cnt
        elif event is TurnEvent.STEP_FAILED:
            cell["failed"] += cnt
        else:
            cell["rejected"] += cnt
        cell["total"] += cnt
        node_density[node_ref] = node_density.get(node_ref, 0) + cnt

    if skipped:
        skipped_seq_samples = _skipped_seq_samples(conn, turn_id)

    groups = [
        HeatmapGroup(
            node_ref=node_ref,
            stage=stage,
            hint_count=cell["hint"],
            failed_count=cell["failed"],
            rejected_count=cell["rejected"],
            total=cell["total"],
        )
        for (node_ref, stage), cell in sorted(
            counts.items(),
            key=lambda item: (
                item[0][0],
                _STAGE_ORDER[item[0][1]],
            ),
        )
    ]
    top = [
        HeatmapTopNode(node_ref=node_ref, density=density)
        for node_ref, density in sorted(
            node_density.items(), key=lambda item: (-item[1], item[0])
        )[:3]
    ]

    elapsed_ms = (time.perf_counter() - started) * 1000
    logger.info(
        "heatmap aggregated: turn_id=%s groups=%d skipped=%d elapsed_ms=%.1f",
        turn_id,
        len(groups),
        skipped,
        elapsed_ms,
    )
    if skipped_seq_samples:
        logger.warning(
            "heatmap skipped events missing node_ref: turn_id=%s seq_samples=%s",
            turn_id,
            skipped_seq_samples,
        )
    return HeatmapAggregate(groups=groups, top=top, skipped=skipped)


def _skipped_seq_samples(
    conn: sqlite3.Connection, turn_id: str
) -> list[int]:
    rows = conn.execute(
        f"SELECT seq FROM events "
        f"WHERE turn_id = ? AND type IN ({_type_placeholders()}) "
        f"AND (json_extract(payload, '$.node_ref') IS NULL "
        f"OR trim(json_extract(payload, '$.node_ref')) = '') "
        f"ORDER BY seq ASC LIMIT ?",
        (turn_id, *sorted(HEATMAP_EVENT_TYPES), _SKIPPED_SAMPLE_LIMIT),
    ).fetchall()
    return [int(row["seq"]) for row in rows]


def list_node_events(
    conn: sqlite3.Connection,
    turn_id: str,
    node_ref: str,
    stage: HeatmapStage | None = None,
    limit: int = 50,
) -> DrilldownResult:
    """按节点引用（可选阶段）过滤事件流，seq 升序，白名单投影。

    stage 经 STAGE_TO_EVENT_TYPES 反查事件类型集合；客户端不得直接
    指定事件类型。命中 idx_events_turn_seq（WHERE 以 turn_id 开头）。
    """
    event_types = (
        STAGE_TO_EVENT_TYPES[stage] if stage is not None else HEATMAP_EVENT_TYPES
    )
    type_sql = ", ".join("?" for _ in event_types)
    where = (
        "turn_id = ? AND type IN (" + type_sql + ") "
        "AND json_extract(payload, '$.node_ref') = ?"
    )
    params: tuple[object, ...] = (turn_id, *sorted(event_types), node_ref)

    rows = conn.execute(
        f"SELECT event_id, type, payload, seq, created_at FROM events "
        f"WHERE {where} ORDER BY seq ASC LIMIT ?",
        (*params, limit),
    ).fetchall()
    total = int(
        conn.execute(
            f"SELECT COUNT(*) AS n FROM events WHERE {where}", params
        ).fetchone()["n"]
    )

    items = [_project_item(row, stage) for row in rows]
    return DrilldownResult(
        items=items,
        total=total,
        truncated=total > len(items),
    )


def _project_item(row: sqlite3.Row, stage: HeatmapStage | None) -> DrilldownItem:
    event = TurnEvent(row["type"])
    projected_stage = EVENT_TO_STAGE[event]
    hint_level: int | None = None
    failed_reason: str | None = None
    attempt: int | None = None
    try:
        payload = json.loads(row["payload"])
        key = _PROJECTION_KEYS[event]
        value = payload.get(key) if isinstance(payload, dict) else None
        if event is TurnEvent.HINT_SHOWN:
            hint_level = value if isinstance(value, int) else None
        elif event is TurnEvent.STEP_FAILED:
            failed_reason = value if isinstance(value, str) else None
        else:
            attempt = value if isinstance(value, int) else None
    except (json.JSONDecodeError, TypeError):
        pass
    return DrilldownItem(
        event_id=str(row["event_id"]),
        seq=int(row["seq"]),
        type=str(row["type"]),
        stage=projected_stage,
        created_at=str(row["created_at"]),
        hint_level=hint_level,
        failed_reason=failed_reason,
        attempt=attempt,
    )