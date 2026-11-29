"""认知热力图（T22）：纯 SQL 聚合 + 单节点下钻。

聚合口径（全部按班级过滤，行只经过 SQLite，不做预计算表）：
- student_count：该节点出现过的学生数（去重）；
- started_count：节点状态不是 PENDING 的学生数；
- done_count：节点状态是 DONE 的学生数；
- hint_count：该节点上 HINT_SHOWN 事件数（按事件 payload 的 order_no 对齐 step）；
- heat：热度 0..100 =（提示数 + 已开始未完成人数）/（学生数 + 提示数）× 100。
  分母里的提示数是"一次提示算一次卡顿"，未开始的学生不计入分子——
  否则全班都没开工的节点也会显示 50 分，把"还没轮到"误读成"卡住"。
- median_minutes：已完成（DONE）学生从 STEP_STARTED 到 STEP_COMPLETED 的
  中位停留分钟数；无已完成样本时为 None（不拿 0 冒充）。
"""

from __future__ import annotations

import sqlite3
from contextlib import closing
from typing import Annotated

from fastapi import APIRouter, Depends, Path

from api.auth import store
from api.auth.audit import log_auth_event
from api.auth.dependencies import require_teacher
from api.auth.errors import class_not_found
from api.auth.models import Principal
from api.db import get_connection
from api.schemas import (
    HeatmapDrilldownResponse,
    HeatmapNode,
    HeatmapResponse,
    HeatmapStudent,
)

router = APIRouter(prefix="/api/classes", tags=["heatmap"])

ClassId = Annotated[str, Path(min_length=1, max_length=64)]
NodeRef = Annotated[str, Path(min_length=1, max_length=128)]


def _deny_class(principal: Principal, class_id: str) -> None:
    log_auth_event(
        "scope",
        "deny",
        user=principal.user_id,
        reason="class_not_found",
        target=class_id,
    )
    raise class_not_found()


def _node_titles(conn: sqlite3.Connection, class_id: str) -> dict[str, str]:
    """最近一次 PLAN_VALIDATED 里的 node_ref → title，仅用于展示。"""
    row = conn.execute(
        "SELECT e.payload FROM events e "
        "JOIN turns t ON t.turn_id = e.turn_id "
        "JOIN accounts a ON a.user_id = t.student_id "
        "WHERE a.class_id = ? AND e.type = 'PLAN_VALIDATED' "
        "ORDER BY e.created_at DESC LIMIT 1",
        (class_id,),
    ).fetchone()
    if row is None:
        return {}
    import json

    try:
        payload = json.loads(str(row["payload"]))
    except ValueError:
        return {}
    nodes = payload.get("nodes") if isinstance(payload, dict) else None
    if not isinstance(nodes, list):
        return {}
    titles: dict[str, str] = {}
    for node in nodes:
        if not isinstance(node, dict):
            continue
        ref = node.get("node_ref")
        title = node.get("title")
        if isinstance(ref, str) and ref:
            titles[ref] = str(title) if title else ref
    return titles


def _total_students(conn: sqlite3.Connection, class_id: str) -> int:
    row = conn.execute(
        "SELECT COUNT(*) AS total FROM accounts "
        "WHERE class_id = ? AND role = 'student'",
        (class_id,),
    ).fetchone()
    return 0 if row is None else int(row["total"])


def _hints_by_node(
    conn: sqlite3.Connection, class_id: str
) -> dict[str, int]:
    rows = conn.execute(
        "SELECT s.node_ref AS node_ref, COUNT(*) AS hints "
        "FROM events e "
        "JOIN turns t ON t.turn_id = e.turn_id "
        "JOIN accounts a ON a.user_id = t.student_id "
        "JOIN steps s ON s.turn_id = e.turn_id "
        "AND s.order_no = CAST(json_extract(e.payload, '$.order_no') AS INTEGER) "
        "WHERE a.class_id = ? AND e.type = 'HINT_SHOWN' "
        "GROUP BY s.node_ref",
        (class_id,),
    ).fetchall()
    return {str(row["node_ref"]): int(row["hints"]) for row in rows}


def _heat(hints: int, students: int, started: int, done: int) -> int:
    """热度 =（提示 + 已开始未完成）/（学生 + 提示）；未开始不进分子。"""
    ceiling = students + hints
    if ceiling <= 0:
        return 0
    stuck = hints + max(started - done, 0)
    value = round(stuck * 100 / ceiling)
    return max(0, min(100, value))


def _minutes_between(started_at: str, completed_at: str) -> float | None:
    """两个 ISO 时间戳之间的分钟数；解析失败或倒序时返回 None。"""
    from datetime import datetime

    try:
        start = datetime.fromisoformat(started_at)
        end = datetime.fromisoformat(completed_at)
    except ValueError:
        return None
    if start.tzinfo is None:
        start = start.replace(tzinfo=None)
    else:
        start = start.astimezone(tz=None).replace(tzinfo=None)
    if end.tzinfo is None:
        end = end.replace(tzinfo=None)
    else:
        end = end.astimezone(tz=None).replace(tzinfo=None)
    seconds = (end - start).total_seconds()
    if seconds < 0:
        return None
    return seconds / 60.0


def _step_durations(
    conn: sqlite3.Connection, class_id: str
) -> tuple[dict[str, list[float]], dict[tuple[str, int], float]]:
    """按节点、按 (turn_id, order_no) 汇总完成步的停留分钟数。"""
    rows = conn.execute(
        "SELECT t.turn_id AS turn_id, s.order_no AS order_no, "
        "s.node_ref AS node_ref, e.type AS type, e.created_at AS created_at "
        "FROM events e "
        "JOIN turns t ON t.turn_id = e.turn_id "
        "JOIN accounts a ON a.user_id = t.student_id "
        "JOIN steps s ON s.turn_id = e.turn_id "
        "AND s.order_no = CAST(json_extract(e.payload, '$.order_no') AS INTEGER) "
        "WHERE a.class_id = ? AND e.type IN ('STEP_STARTED', 'STEP_COMPLETED') "
        "ORDER BY t.turn_id, s.order_no, e.seq",
        (class_id,),
    ).fetchall()
    starts: dict[tuple[str, int], str] = {}
    by_node: dict[str, list[float]] = {}
    by_step: dict[tuple[str, int], float] = {}
    for row in rows:
        key = (str(row["turn_id"]), int(row["order_no"]))
        if row["type"] == "STEP_STARTED":
            starts.setdefault(key, str(row["created_at"]))
            continue
        started_at = starts.get(key)
        if started_at is None:
            continue
        minutes = _minutes_between(started_at, str(row["created_at"]))
        if minutes is None:
            continue
        by_step[key] = minutes
        by_node.setdefault(str(row["node_ref"]), []).append(minutes)
    return by_node, by_step


def _median(values: list[float]) -> float | None:
    if not values:
        return None
    from statistics import median

    return round(median(values), 1)


@router.get("/{class_id}/heatmap", response_model=HeatmapResponse)
def get_heatmap(
    class_id: ClassId,
    principal: Principal = Depends(require_teacher),
) -> HeatmapResponse:
    normalized = class_id.strip()
    if not normalized:
        raise class_not_found()
    if store.get_class_for_teacher(normalized, principal.user_id) is None:
        _deny_class(principal, normalized)

    with closing(get_connection()) as conn:
        rows = conn.execute(
            "SELECT s.node_ref AS node_ref, "
            "COUNT(DISTINCT t.student_id) AS students, "
            "COUNT(DISTINCT CASE WHEN s.status <> 'PENDING' "
            "THEN t.student_id END) AS started, "
            "COUNT(DISTINCT CASE WHEN s.status = 'DONE' "
            "THEN t.student_id END) AS done "
            "FROM steps s "
            "JOIN turns t ON t.turn_id = s.turn_id "
            "JOIN accounts a ON a.user_id = t.student_id "
            "WHERE a.class_id = ? "
            "GROUP BY s.node_ref "
            "ORDER BY s.node_ref",
            (normalized,),
        ).fetchall()
        titles = _node_titles(conn, normalized)
        hints = _hints_by_node(conn, normalized)
        total = _total_students(conn, normalized)
        durations, _ = _step_durations(conn, normalized)

    nodes = [
        HeatmapNode(
            node_ref=str(row["node_ref"]),
            title=titles.get(str(row["node_ref"]), str(row["node_ref"])),
            student_count=int(row["students"]),
            started_count=int(row["started"]),
            done_count=int(row["done"]),
            hint_count=hints.get(str(row["node_ref"]), 0),
            heat=_heat(
                hints.get(str(row["node_ref"]), 0),
                int(row["students"]),
                int(row["started"]),
                int(row["done"]),
            ),
            median_minutes=_median(durations.get(str(row["node_ref"]), [])),
        )
        for row in rows
    ]
    return HeatmapResponse(
        class_id=normalized, total_students=total, nodes=nodes
    )


@router.get(
    "/{class_id}/heatmap/{node_ref}", response_model=HeatmapDrilldownResponse
)
def get_heatmap_drilldown(
    class_id: ClassId,
    node_ref: NodeRef,
    principal: Principal = Depends(require_teacher),
) -> HeatmapDrilldownResponse:
    normalized = class_id.strip()
    if not normalized:
        raise class_not_found()
    if store.get_class_for_teacher(normalized, principal.user_id) is None:
        _deny_class(principal, normalized)

    with closing(get_connection()) as conn:
        rows = conn.execute(
            "SELECT t.student_id AS student_id, a.display_name AS display_name, "
            "s.status AS status, t.created_at AS created_at, "
            "t.turn_id AS turn_id, s.order_no AS order_no "
            "FROM steps s "
            "JOIN turns t ON t.turn_id = s.turn_id "
            "JOIN accounts a ON a.user_id = t.student_id "
            "WHERE a.class_id = ? AND s.node_ref = ? "
            "ORDER BY t.created_at DESC",
            (normalized, node_ref),
        ).fetchall()
        hint_rows = conn.execute(
            "SELECT t.student_id AS student_id, COUNT(*) AS hints "
            "FROM events e "
            "JOIN turns t ON t.turn_id = e.turn_id "
            "JOIN accounts a ON a.user_id = t.student_id "
            "JOIN steps s ON s.turn_id = e.turn_id "
            "AND s.order_no = CAST(json_extract(e.payload, '$.order_no') AS INTEGER) "
            "WHERE a.class_id = ? AND e.type = 'HINT_SHOWN' AND s.node_ref = ? "
            "GROUP BY t.student_id",
            (normalized, node_ref),
        ).fetchall()
        _, durations = _step_durations(conn, normalized)

    hints_by_student = {
        str(row["student_id"]): int(row["hints"]) for row in hint_rows
    }
    seen: set[str] = set()
    students: list[HeatmapStudent] = []
    for row in rows:
        student_id = str(row["student_id"])
        if student_id in seen:
            continue
        seen.add(student_id)
        students.append(
            HeatmapStudent(
                student_id=student_id,
                display_name=str(row["display_name"]),
                status=str(row["status"]),
                hint_count=hints_by_student.get(student_id, 0),
                minutes=durations.get(
                    (str(row["turn_id"]), int(row["order_no"]))
                ),
            )
        )
    return HeatmapDrilldownResponse(
        class_id=normalized, node_ref=node_ref, students=students
    )
