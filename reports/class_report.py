"""班级周报（只读聚合）：把一周里发生的事按学生数出来。

口径（写死在这里，避免前端各算一套）：

- 窗口右端 = 该班**最后一条事件所在的 UTC 日期**，而不是 `now`。
  理由与 `progress/trend.py` 一致：同一份数据任何时候打开都应该是同一张表；
  没有事件时退化为"今天"的空报告，而不是报错。
- 只数窗口内的**事件**，不看当前状态：`STEP_COMPLETED` 记"完成步数"、
  `HINT_SHOWN` 记"要过提示"、`STEP_FAILED` 记"未通过"；
  提交物与批改按创建时间算，同样只取窗口内的行。
- 差异率沿用 B4 口径：`confirmed` 且 `ai_score` 非空的行，`|score - ai_score| <= 10` 记命中。
- 不推断"进步/退步"，只给计数；解读留给教师。
"""

from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone

DEFAULT_REPORT_DAYS = 7
MAX_REPORT_DAYS = 30
HIT_TOLERANCE = 10

_EVENT_FIELDS = {
    "HINT_SHOWN": "hints",
    "STEP_FAILED": "failed",
    "STEP_COMPLETED": "completed",
    "GATE_REJECTED": "rejected",
}


@dataclass(frozen=True)
class StudentReport:
    student_id: str
    display_name: str
    turns: int
    completed: int
    hints: int
    failed: int
    rejected: int
    submissions: int
    assessments: int
    last_activity: str | None
    previous_completed: int = 0
    previous_hints: int = 0


@dataclass(frozen=True)
class NodeReport:
    node_ref: str
    title: str
    hints: int
    failed: int
    completed: int
    rejected: int
    submissions: int


@dataclass(frozen=True)
class ClassReport:
    class_id: str
    days: int
    start_date: str
    end_date: str
    student_count: int
    active_students: int
    turns: int
    completed: int
    hints: int
    failed: int
    rejected: int
    submissions: int
    assessments: int
    degraded_evaluations: int
    confirmed_evaluations: int
    mean_abs_diff: float | None
    hit_rate: float | None
    students: tuple[StudentReport, ...] = field(default=())
    previous_start_date: str = ""
    previous_end_date: str = ""
    previous_turns: int = 0
    previous_completed: int = 0
    previous_hints: int = 0
    previous_failed: int = 0
    previous_submissions: int = 0
    nodes: tuple[NodeReport, ...] = field(default=())


def _parse_day(value: str) -> date:
    text = value.replace("Z", "+00:00")
    try:
        return datetime.fromisoformat(text).astimezone(timezone.utc).date()
    except ValueError:
        return datetime.now(timezone.utc).date()


def _anchor(conn: sqlite3.Connection, class_id: str) -> date:
    row = conn.execute(
        "SELECT MAX(e.created_at) AS latest FROM events e "
        "JOIN turns t ON t.turn_id = e.turn_id "
        "JOIN accounts a ON a.user_id = t.student_id "
        "WHERE a.class_id = ?",
        (class_id,),
    ).fetchone()
    latest = row["latest"] if row is not None else None
    if latest is None:
        return datetime.now(timezone.utc).date()
    return _parse_day(str(latest))


def _student_rows(conn: sqlite3.Connection, class_id: str) -> list[dict[str, object]]:
    rows = conn.execute(
        "SELECT a.user_id AS student_id, a.display_name AS display_name "
        "FROM accounts a WHERE a.class_id = ? AND a.role = 'student' "
        "ORDER BY a.display_name, a.user_id",
        (class_id,),
    ).fetchall()
    return [dict(row) for row in rows]


def _node_counts(
    conn: sqlite3.Connection, class_id: str, start_text: str, end_text: str
) -> dict[str, dict[str, int]]:
    """窗口内按知识点计数：事件经 payload.order_no 或 steps 映射到 node_ref。

    只统计有 node_ref 的事件；提交物按自身 node_ref 计数。
    没有 node_ref 的事件（例如 TURN_CREATED）不进入知识点维度——它们不属于任何节点，
    硬分配会把"开始学习"算到第一个知识点头上。
    """
    counts: dict[str, dict[str, int]] = {}

    def bump(node_ref: str, field_name: str) -> None:
        bucket = counts.setdefault(node_ref, {})
        bucket[field_name] = bucket.get(field_name, 0) + 1

    for row in conn.execute(
        "SELECT COALESCE(json_extract(e.payload, '$.node_ref'), s.node_ref) AS node_ref, "
        "e.type AS type FROM events e "
        "JOIN turns t ON t.turn_id = e.turn_id "
        "JOIN accounts a ON a.user_id = t.student_id "
        "LEFT JOIN steps s ON s.turn_id = e.turn_id "
        "  AND s.order_no = CAST(json_extract(e.payload, '$.order_no') AS INTEGER) "
        "WHERE a.class_id = ? AND e.created_at >= ? AND e.created_at < ? "
        "  AND e.type IN ('HINT_SHOWN', 'STEP_FAILED', 'STEP_COMPLETED', 'GATE_REJECTED')",
        (class_id, start_text, end_text),
    ).fetchall():
        node_ref = row["node_ref"]
        if node_ref is None:
            continue
        field_name = _EVENT_FIELDS.get(str(row["type"]))
        if field_name is not None:
            bump(str(node_ref), field_name)

    for row in conn.execute(
        "SELECT s.node_ref AS node_ref FROM submissions s "
        "JOIN turns t ON t.turn_id = s.turn_id "
        "JOIN accounts a ON a.user_id = t.student_id "
        "WHERE a.class_id = ? AND s.created_at >= ? AND s.created_at < ? "
        "  AND s.node_ref IS NOT NULL",
        (class_id, start_text, end_text),
    ).fetchall():
        bump(str(row["node_ref"]), "submissions")
    return counts


def _node_titles(conn: sqlite3.Connection, class_id: str) -> dict[str, str]:
    """取该班最近一次 PLAN_VALIDATED 里的节点标题；找不到就退回 node_ref 本身。"""
    titles: dict[str, str] = {}
    row = conn.execute(
        "SELECT e.payload AS payload FROM events e JOIN turns t ON t.turn_id = e.turn_id "
        "JOIN accounts a ON a.user_id = t.student_id "
        "WHERE a.class_id = ? AND e.type = 'PLAN_VALIDATED' "
        "ORDER BY e.created_at DESC, e.seq DESC LIMIT 1",
        (class_id,),
    ).fetchone()
    if row is None:
        return titles
    try:
        payload = json.loads(str(row["payload"]))
    except (TypeError, ValueError):
        return titles
    for node in payload.get("nodes") or []:
        if not isinstance(node, dict):
            continue
        node_ref = str(node.get("node_ref") or "")
        title = str(node.get("title") or "")
        if node_ref != "" and title != "":
            titles[node_ref] = title
    return titles


def build_report(
    conn: sqlite3.Connection, *, class_id: str, days: int = DEFAULT_REPORT_DAYS
) -> ClassReport:
    """按窗口聚合班级活动；纯读，不写任何表。"""
    days = max(1, min(int(days), MAX_REPORT_DAYS))
    end_day = _anchor(conn, class_id)
    start_day = end_day - timedelta(days=days - 1)
    start_text = f"{start_day.isoformat()}T00:00:00"
    end_text = f"{(end_day + timedelta(days=1)).isoformat()}T00:00:00"

    buckets: dict[str, StudentReport] = {}
    for row in _student_rows(conn, class_id):
        student_id = str(row["student_id"])
        buckets[student_id] = StudentReport(
            student_id=student_id,
            display_name=str(row["display_name"] or student_id),
            turns=0,
            completed=0,
            hints=0,
            failed=0,
            rejected=0,
            submissions=0,
            assessments=0,
            last_activity=None,
        )

    last_seen: dict[str, str] = {}
    for row in conn.execute(
        "SELECT t.student_id AS student_id, e.type AS type, e.created_at AS created_at "
        "FROM events e JOIN turns t ON t.turn_id = e.turn_id "
        "JOIN accounts a ON a.user_id = t.student_id "
        "WHERE a.class_id = ? AND e.created_at >= ? AND e.created_at < ?",
        (class_id, start_text, end_text),
    ).fetchall():
        student_id = str(row["student_id"])
        item = buckets.get(student_id)
        if item is None:
            continue
        created_at = str(row["created_at"])
        event_type = str(row["type"])
        if event_type == "TURN_CREATED":
            buckets[student_id] = _replace(item, turns=item.turns + 1)
            item = buckets[student_id]
        field_name = _EVENT_FIELDS.get(event_type)
        if field_name is not None:
            buckets[student_id] = _replace(item, **{field_name: getattr(item, field_name) + 1})
        if student_id not in last_seen or created_at > last_seen[student_id]:
            last_seen[student_id] = created_at

    for row in conn.execute(
        "SELECT t.student_id AS student_id, COUNT(*) AS total "
        "FROM submissions s JOIN turns t ON t.turn_id = s.turn_id "
        "JOIN accounts a ON a.user_id = t.student_id "
        "WHERE a.class_id = ? AND s.created_at >= ? AND s.created_at < ? "
        "GROUP BY t.student_id",
        (class_id, start_text, end_text),
    ).fetchall():
        student_id = str(row["student_id"])
        item = buckets.get(student_id)
        if item is not None:
            buckets[student_id] = _replace(item, submissions=int(row["total"] or 0))

    for row in conn.execute(
        "SELECT t.student_id AS student_id, COUNT(*) AS total "
        "FROM assessments s JOIN turns t ON t.turn_id = s.turn_id "
        "JOIN accounts a ON a.user_id = t.student_id "
        "WHERE a.class_id = ? AND s.created_at >= ? AND s.created_at < ? "
        "GROUP BY t.student_id",
        (class_id, start_text, end_text),
    ).fetchall():
        student_id = str(row["student_id"])
        item = buckets.get(student_id)
        if item is not None:
            buckets[student_id] = _replace(item, assessments=int(row["total"] or 0))

    for student_id, created_at in last_seen.items():
        item = buckets.get(student_id)
        if item is not None:
            buckets[student_id] = _replace(item, last_activity=created_at)

    students = sorted(
        buckets.values(), key=lambda item: (item.completed, item.hints), reverse=True
    )

    previous_start = start_day - timedelta(days=days)
    previous_start_text = f"{previous_start.isoformat()}T00:00:00"
    previous_end_text = start_text
    previous = _window_counts(conn, class_id, previous_start_text, previous_end_text)
    students = [
        _replace(
            item,
            previous_completed=int(previous.get(item.student_id, {}).get("completed", 0)),
            previous_hints=int(previous.get(item.student_id, {}).get("hints", 0)),
        )
        for item in students
    ]

    degraded = 0
    confirmed = 0
    diffs: list[int] = []
    for row in conn.execute(
        "SELECT e.state AS state, e.degraded AS degraded, e.ai_score AS ai_score, "
        "e.score AS score, e.created_at AS created_at "
        "FROM evaluations e JOIN turns t ON t.turn_id = e.turn_id "
        "JOIN accounts a ON a.user_id = t.student_id "
        "WHERE a.class_id = ?",
        (class_id,),
    ).fetchall():
        created_at = str(row["created_at"])
        if created_at < start_text or created_at >= end_text:
            continue
        if int(row["degraded"] or 0) == 1:
            degraded += 1
        if str(row["state"]) == "confirmed":
            confirmed += 1
            if row["ai_score"] is not None and row["score"] is not None:
                diffs.append(int(row["score"]) - int(row["ai_score"]))

    mean_abs = round(sum(abs(item) for item in diffs) / len(diffs), 2) if diffs else None
    hit_rate = (
        round(sum(1 for item in diffs if abs(item) <= HIT_TOLERANCE) / len(diffs), 3)
        if diffs
        else None
    )

    return ClassReport(
        class_id=class_id,
        days=days,
        start_date=start_day.isoformat(),
        end_date=end_day.isoformat(),
        student_count=len(buckets),
        active_students=sum(1 for item in students if item.last_activity is not None),
        turns=sum(item.turns for item in students),
        completed=sum(item.completed for item in students),
        hints=sum(item.hints for item in students),
        failed=sum(item.failed for item in students),
        rejected=sum(item.rejected for item in students),
        submissions=sum(item.submissions for item in students),
        assessments=sum(item.assessments for item in students),
        degraded_evaluations=degraded,
        confirmed_evaluations=confirmed,
        mean_abs_diff=mean_abs,
        hit_rate=hit_rate,
        students=tuple(students),
        previous_start_date=previous_start.isoformat(),
        previous_end_date=(start_day - timedelta(days=1)).isoformat(),
        previous_turns=sum(int(item.get("turns", 0)) for item in previous.values()),
        previous_completed=sum(int(item.get("completed", 0)) for item in previous.values()),
        previous_hints=sum(int(item.get("hints", 0)) for item in previous.values()),
        previous_failed=sum(int(item.get("failed", 0)) for item in previous.values()),
        previous_submissions=sum(
            int(item.get("submissions", 0)) for item in previous.values()
        ),
        nodes=_node_reports(conn, class_id, start_text, end_text),
    )


def _node_reports(
    conn: sqlite3.Connection, class_id: str, start_text: str, end_text: str
) -> tuple[NodeReport, ...]:
    """知识点维度：按"卡点最重"排序（未通过 + 提示 降序），零记录的节点不出现。"""
    counts = _node_counts(conn, class_id, start_text, end_text)
    titles = _node_titles(conn, class_id)
    items = [
        NodeReport(
            node_ref=node_ref,
            title=titles.get(node_ref, node_ref),
            hints=int(bucket.get("hints", 0)),
            failed=int(bucket.get("failed", 0)),
            completed=int(bucket.get("completed", 0)),
            rejected=int(bucket.get("rejected", 0)),
            submissions=int(bucket.get("submissions", 0)),
        )
        for node_ref, bucket in counts.items()
    ]
    items.sort(
        key=lambda item: (item.failed + item.hints, item.node_ref),
        reverse=True,
    )
    return tuple(items)


def _window_counts(
    conn: sqlite3.Connection, class_id: str, start_text: str, end_text: str
) -> dict[str, dict[str, int]]:
    """窗口内的逐学生计数（上一周期对比用；口径与主窗口完全一致）。"""
    counts: dict[str, dict[str, int]] = {}
    for row in conn.execute(
        "SELECT t.student_id AS student_id, e.type AS type, COUNT(*) AS total "
        "FROM events e JOIN turns t ON t.turn_id = e.turn_id "
        "JOIN accounts a ON a.user_id = t.student_id "
        "WHERE a.class_id = ? AND e.created_at >= ? AND e.created_at < ? "
        "GROUP BY t.student_id, e.type",
        (class_id, start_text, end_text),
    ).fetchall():
        student_id = str(row["student_id"])
        bucket = counts.setdefault(student_id, {})
        event_type = str(row["type"])
        total = int(row["total"] or 0)
        if event_type == "TURN_CREATED":
            bucket["turns"] = bucket.get("turns", 0) + total
        field_name = _EVENT_FIELDS.get(event_type)
        if field_name is not None:
            bucket[field_name] = bucket.get(field_name, 0) + total

    for row in conn.execute(
        "SELECT t.student_id AS student_id, COUNT(*) AS total "
        "FROM submissions s JOIN turns t ON t.turn_id = s.turn_id "
        "JOIN accounts a ON a.user_id = t.student_id "
        "WHERE a.class_id = ? AND s.created_at >= ? AND s.created_at < ? "
        "GROUP BY t.student_id",
        (class_id, start_text, end_text),
    ).fetchall():
        student_id = str(row["student_id"])
        counts.setdefault(student_id, {})["submissions"] = int(row["total"] or 0)
    return counts


def _replace(item: StudentReport, **changes: object) -> StudentReport:
    data = {
        "student_id": item.student_id,
        "display_name": item.display_name,
        "turns": item.turns,
        "completed": item.completed,
        "hints": item.hints,
        "failed": item.failed,
        "rejected": item.rejected,
        "submissions": item.submissions,
        "assessments": item.assessments,
        "last_activity": item.last_activity,
    }
    data.update(changes)
    return StudentReport(**data)  # type: ignore[arg-type]
