"""班级「学生 × 知识点」矩阵（只读聚合）。

与周报（`reports/class_report.py`）分开的原因：
周报回答"这一周班级发生了什么"，矩阵回答"谁卡在哪个知识点"。
两张表放在一起会变成表格墙，所以矩阵单独出端点与单独的面板。

口径：

- 窗口与周报一致：右端取该班最后一条证据事件所在日，不取 `now`。
- 单元格只数三类事件：`HINT_SHOWN`（要过提示）、`STEP_FAILED`（未通过）、
  `STEP_COMPLETED`（完成）；提交物按 `submissions.node_ref` 另计。
- 事件到知识点用 `payload.node_ref`，没有则用 `payload.order_no` 经 steps 映射；
  两者都没有的事件不进矩阵（不硬分配）。
- 行 = 全班学生（含零记录），列 = 课程节点（`curriculum/path_rules.yaml`）∪ 窗口内出现过的节点。
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass, field
from datetime import timedelta

from assessments.rules import load_rules
from reports.class_report import DEFAULT_REPORT_DAYS, MAX_REPORT_DAYS, _anchor

_EVENT_TYPES = ("HINT_SHOWN", "STEP_FAILED", "STEP_COMPLETED")


@dataclass(frozen=True)
class MatrixCell:
    node_ref: str
    hints: int = 0
    failed: int = 0
    completed: int = 0
    submissions: int = 0

    @property
    def stuck(self) -> int:
        return self.hints + self.failed


@dataclass(frozen=True)
class MatrixRow:
    student_id: str
    display_name: str
    cells: tuple[MatrixCell, ...] = field(default_factory=tuple)


@dataclass(frozen=True)
class MatrixReport:
    class_id: str
    days: int
    start_date: str
    end_date: str
    nodes: tuple[tuple[str, str], ...] = field(default_factory=tuple)
    students: tuple[MatrixRow, ...] = field(default_factory=tuple)


def _course_nodes() -> tuple[tuple[str, str], ...]:
    try:
        rules = load_rules()
    except (OSError, ValueError):
        return ()
    return tuple((node.ref, node.title) for node in rules.nodes)


def _students(conn: sqlite3.Connection, class_id: str) -> list[tuple[str, str]]:
    rows = conn.execute(
        "SELECT user_id, display_name FROM accounts "
        "WHERE class_id = ? AND role = 'student' ORDER BY display_name",
        (class_id,),
    ).fetchall()
    return [(str(row["user_id"]), str(row["display_name"] or row["user_id"])) for row in rows]


def _cells(
    conn: sqlite3.Connection, class_id: str, start_text: str, end_text: str
) -> dict[tuple[str, str], dict[str, int]]:
    table: dict[tuple[str, str], dict[str, int]] = {}

    def bump(student_id: str, node_ref: str, field_name: str) -> None:
        bucket = table.setdefault((student_id, node_ref), {})
        bucket[field_name] = bucket.get(field_name, 0) + 1

    markers = ", ".join("?" for _ in _EVENT_TYPES)
    for row in conn.execute(
        "SELECT t.student_id AS student_id, "
        "COALESCE(json_extract(e.payload, '$.node_ref'), s.node_ref) AS node_ref, "
        "e.type AS type FROM events e "
        "JOIN turns t ON t.turn_id = e.turn_id "
        "JOIN accounts a ON a.user_id = t.student_id "
        "LEFT JOIN steps s ON s.turn_id = e.turn_id "
        "  AND s.order_no = CAST(json_extract(e.payload, '$.order_no') AS INTEGER) "
        f"WHERE a.class_id = ? AND e.created_at >= ? AND e.created_at < ? AND e.type IN ({markers})",
        (class_id, start_text, end_text, *_EVENT_TYPES),
    ).fetchall():
        node_ref = row["node_ref"]
        if node_ref is None:
            continue
        field_name = {"HINT_SHOWN": "hints", "STEP_FAILED": "failed", "STEP_COMPLETED": "completed"}[
            str(row["type"])
        ]
        bump(str(row["student_id"]), str(node_ref), field_name)

    for row in conn.execute(
        "SELECT t.student_id AS student_id, s.node_ref AS node_ref FROM submissions s "
        "JOIN turns t ON t.turn_id = s.turn_id "
        "JOIN accounts a ON a.user_id = t.student_id "
        "WHERE a.class_id = ? AND s.created_at >= ? AND s.created_at < ? "
        "AND s.node_ref IS NOT NULL",
        (class_id, start_text, end_text),
    ).fetchall():
        bump(str(row["student_id"]), str(row["node_ref"]), "submissions")
    return table


def build_matrix(
    conn: sqlite3.Connection, *, class_id: str, days: int = DEFAULT_REPORT_DAYS
) -> MatrixReport:
    days = max(1, min(int(days), MAX_REPORT_DAYS))
    end_day = _anchor(conn, class_id)
    start_day = end_day - timedelta(days=days - 1)
    start_text = f"{start_day.isoformat()}T00:00:00"
    end_text = f"{(end_day + timedelta(days=1)).isoformat()}T00:00:00"

    table = _cells(conn, class_id, start_text, end_text)

    course = list(_course_nodes())
    known = {ref for ref, _ in course}
    observed = {node_ref for _, node_ref in table}
    if observed and not (observed & known):
        # 全班计划都不在课程图谱里：只显示实际出现的计划节点，
        # 不用整门课程把表格填满。
        nodes = tuple((ref, ref) for ref in sorted(observed))
    else:
        extra = sorted(observed - known)
        nodes = tuple(course) + tuple((ref, ref) for ref in extra)

    students: list[MatrixRow] = []
    for student_id, display_name in _students(conn, class_id):
        cells = []
        for node_ref, _ in nodes:
            bucket = table.get((student_id, node_ref), {})
            cells.append(
                MatrixCell(
                    node_ref=node_ref,
                    hints=int(bucket.get("hints", 0)),
                    failed=int(bucket.get("failed", 0)),
                    completed=int(bucket.get("completed", 0)),
                    submissions=int(bucket.get("submissions", 0)),
                )
            )
        students.append(
            MatrixRow(student_id=student_id, display_name=display_name, cells=tuple(cells))
        )

    return MatrixReport(
        class_id=class_id,
        days=days,
        start_date=start_day.isoformat(),
        end_date=end_day.isoformat(),
        nodes=nodes,
        students=tuple(students),
    )
