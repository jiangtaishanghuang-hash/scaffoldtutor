"""学习者状态摘要：纯函数式重算，只读。

判定优先级写死在这里（并写进 docstring），因为"为什么这个节点显示需要复习"
必须能由代码复述——不能只是某个 SQL 恰好算出来的结果：

1. 前测 `mastered` 且步骤已完成 → master（两条独立证据互相印证）
2. 前测 `needs_review` → needs_review
3. 失败 ≥ 2 次 或 提示 ≥ 3 次 → needs_review（冲突降级，与 path_rules 的
   `conflict.downgrade_mastered_when` 同口径）
4. 步骤已完成（无冲突）→ mastered
5. 步骤进行中，或没有步骤但已有证据 → in_progress
6. 步骤全未开始 → not_started
7. 既没有步骤也没有证据 → insufficient（"还没学到"不等于"学过没考"）
"""

from __future__ import annotations

import json
import sqlite3
from typing import Any

from progress import trend
from progress.enums import (
    FAILED_DOWNGRADE_THRESHOLD,
    HINT_DOWNGRADE_THRESHOLD,
    ProgressLevel,
)
from progress.models import NodeProgress, ProgressSummary

_EVIDENCE_EVENTS = ("HINT_SHOWN", "STEP_FAILED", "GATE_REJECTED", "STEP_STARTED", "STEP_COMPLETED")


def _load_payload(raw: object) -> dict[str, Any]:
    if not isinstance(raw, str):
        return {}
    try:
        value = json.loads(raw)
    except json.JSONDecodeError:
        return {}
    return value if isinstance(value, dict) else {}


def _plan_nodes(conn: sqlite3.Connection, turn_id: str) -> list[tuple[str, str | None]]:
    row = conn.execute(
        "SELECT payload FROM events WHERE turn_id = ? AND type = 'PLAN_VALIDATED' "
        "ORDER BY seq DESC LIMIT 1",
        (turn_id,),
    ).fetchone()
    if row is None:
        return []
    payload = _load_payload(row["payload"])
    nodes = payload.get("nodes")
    if not isinstance(nodes, list):
        return []
    ordered: list[tuple[str, str | None]] = []
    for item in nodes:
        if not isinstance(item, dict):
            continue
        ref = item.get("node_ref")
        if not isinstance(ref, str) or not ref.strip():
            continue
        title = item.get("title")
        ordered.append((ref, str(title) if isinstance(title, str) else None))
    return ordered


def _max_of(values: list[str]) -> str | None:
    meaningful = [value for value in values if value]
    return max(meaningful) if meaningful else None


def _latest_assessment(rows: list[sqlite3.Row]) -> dict[str, str]:
    levels: dict[str, str] = {}
    for row in rows:
        node_ref = str(row["node_ref"])
        created_at = str(row["created_at"])
        current = levels.get(node_ref)
        if current is None:
            levels[node_ref] = f"{created_at}|{row['level']}"
            continue
        if created_at >= current.split("|", 1)[0]:
            levels[node_ref] = f"{created_at}|{row['level']}"
    return {node: value.split("|", 1)[1] for node, value in levels.items()}


def summarize(conn: sqlite3.Connection, turn_id: str) -> ProgressSummary:
    """重算一个回合的节点状态；只读、可复算、不做归属校验。"""
    steps = conn.execute(
        "SELECT node_ref, status, order_no, created_at FROM steps "
        "WHERE turn_id = ? ORDER BY order_no",
        (turn_id,),
    ).fetchall()
    step_by_order: dict[int, str] = {
        int(row["order_no"]): str(row["node_ref"]) for row in steps
    }
    step_status: dict[str, str] = {}
    step_created: dict[str, str] = {}
    # 同一 node_ref 可能有多个步骤：RUNNING > PENDING > DONE。
    # 只要还有一步没完成，节点就不能算 DONE（旧实现会先 PENDING 后 DONE 误判）。
    _STATUS_PRIORITY = {"DONE": 0, "PENDING": 1, "RUNNING": 2}
    for row in steps:
        node_ref = str(row["node_ref"])
        status = str(row["status"])
        current = step_status.get(node_ref)
        if current is None or _STATUS_PRIORITY.get(status, 1) > _STATUS_PRIORITY.get(current, 1):
            step_status[node_ref] = status
        step_created[node_ref] = str(row["created_at"])

    events = conn.execute(
        "SELECT type, payload, created_at FROM events "
        f"WHERE turn_id = ? AND type IN ({', '.join('?' for _ in _EVIDENCE_EVENTS)}) "
        "ORDER BY seq",
        (turn_id, *_EVIDENCE_EVENTS),
    ).fetchall()

    hint_count: dict[str, int] = {}
    failed_count: dict[str, int] = {}
    event_times: dict[str, list[str]] = {}
    for row in events:
        payload = _load_payload(row["payload"])
        node_ref = payload.get("node_ref")
        if not isinstance(node_ref, str) or not node_ref:
            order_no = payload.get("order_no")
            if isinstance(order_no, int) and order_no in step_by_order:
                node_ref = step_by_order[order_no]
        if not isinstance(node_ref, str) or not node_ref:
            continue
        created_at = str(row["created_at"])
        event_times.setdefault(node_ref, []).append(created_at)
        if row["type"] == "HINT_SHOWN":
            hint_count[node_ref] = hint_count.get(node_ref, 0) + 1
        elif row["type"] == "STEP_FAILED":
            failed_count[node_ref] = failed_count.get(node_ref, 0) + 1

    submissions = conn.execute(
        "SELECT node_ref, created_at FROM submissions "
        "WHERE turn_id = ? AND node_ref IS NOT NULL",
        (turn_id,),
    ).fetchall()
    submission_count: dict[str, int] = {}
    submission_times: dict[str, list[str]] = {}
    for row in submissions:
        node_ref = str(row["node_ref"])
        submission_count[node_ref] = submission_count.get(node_ref, 0) + 1
        submission_times.setdefault(node_ref, []).append(str(row["created_at"]))

    assessments = conn.execute(
        "SELECT node_ref, level, created_at FROM assessments WHERE turn_id = ?",
        (turn_id,),
    ).fetchall()
    assessment_level = _latest_assessment(list(assessments))
    assessment_times: dict[str, list[str]] = {}
    for row in assessments:
        assessment_times.setdefault(str(row["node_ref"]), []).append(str(row["created_at"]))

    # 节点全集与其顺序：计划顺序优先，其次按首次出现（步骤 order_no、前测、提交物）。
    order: list[str] = []
    titles: dict[str, str | None] = {}
    for ref, title in _plan_nodes(conn, turn_id):
        if ref not in titles:
            order.append(ref)
            titles[ref] = title
    for row in steps:
        ref = str(row["node_ref"])
        if ref not in titles:
            order.append(ref)
            titles[ref] = None
    for source in (assessment_level, submission_count):
        for ref in source:
            if ref not in titles:
                order.append(ref)
                titles[ref] = None

    nodes: list[NodeProgress] = []
    for ref in order:
        level = _level_for(
            step=step_status.get(ref),
            assessment=assessment_level.get(ref),
            hints=hint_count.get(ref, 0),
            failed=failed_count.get(ref, 0),
            submissions=submission_count.get(ref, 0),
        )
        sources: list[str] = []
        if assessment_level.get(ref):
            sources.append(f"assessment:{assessment_level[ref]}")
        if step_status.get(ref):
            sources.append(f"step:{step_status[ref].lower()}")
        if hint_count.get(ref):
            sources.append(f"hint:{hint_count[ref]}")
        if failed_count.get(ref):
            sources.append(f"failed:{failed_count[ref]}")
        if submission_count.get(ref):
            sources.append(f"submission:{submission_count[ref]}")
        evidence_count = (
            (1 if step_status.get(ref) else 0)
            + hint_count.get(ref, 0)
            + failed_count.get(ref, 0)
            + submission_count.get(ref, 0)
            + (1 if assessment_level.get(ref) else 0)
        )
        updated_at = _max_of(
            [step_created.get(ref, "")]
            + event_times.get(ref, [])
            + submission_times.get(ref, [])
            + assessment_times.get(ref, [])
        )
        nodes.append(
            NodeProgress(
                node_ref=ref,
                title=titles.get(ref),
                level=level,
                evidence_count=evidence_count,
                updated_at=updated_at,
                sources=tuple(sources),
                step_status=step_status.get(ref),
                assessment_level=assessment_level.get(ref),
                hint_count=hint_count.get(ref, 0),
                failed_count=failed_count.get(ref, 0),
                submission_count=submission_count.get(ref, 0),
            )
        )

    return ProgressSummary(
        turn_id=turn_id,
        nodes=tuple(nodes),
        updated_at=_max_of([node.updated_at or "" for node in nodes]),
    )


def _level_for(
    *,
    step: str | None,
    assessment: str | None,
    hints: int,
    failed: int,
    submissions: int,
) -> ProgressLevel:
    if assessment == "mastered" and step == "DONE":
        return ProgressLevel.MASTERED
    if assessment == "needs_review":
        return ProgressLevel.NEEDS_REVIEW
    if failed >= FAILED_DOWNGRADE_THRESHOLD or hints >= HINT_DOWNGRADE_THRESHOLD:
        return ProgressLevel.NEEDS_REVIEW
    if step == "DONE":
        return ProgressLevel.MASTERED
    if step == "RUNNING":
        return ProgressLevel.IN_PROGRESS
    if step == "PENDING":
        return ProgressLevel.NOT_STARTED
    if submissions > 0 or assessment == "unknown":
        return ProgressLevel.IN_PROGRESS
    return ProgressLevel.INSUFFICIENT


def load_trend(
    conn: sqlite3.Connection, turn_id: str, days: int = trend.DEFAULT_TREND_DAYS
) -> trend.Trend:
    """最近 N 天的事件计数；只读、可复算，不做归属校验。"""
    rows = conn.execute(
        "SELECT type, created_at FROM events WHERE turn_id = ? ORDER BY seq",
        (turn_id,),
    ).fetchall()
    return trend.build_trend(
        [(str(row["type"]), str(row["created_at"])) for row in rows],
        turn_id=turn_id,
        days=days,
    )
