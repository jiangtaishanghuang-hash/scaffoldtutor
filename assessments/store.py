from __future__ import annotations

import json
import sqlite3

from assessments.enums import AssessmentLevel
from assessments.models import AssessmentRow

_COLUMNS = (
    "assessment_id",
    "turn_id",
    "student_id",
    "node_ref",
    "level",
    "correct_count",
    "total_count",
    "answers",
    "created_at",
)


def _to_row(row: sqlite3.Row) -> AssessmentRow:
    raw_answers = row["answers"]
    try:
        answers = json.loads(str(raw_answers))
    except json.JSONDecodeError:
        answers = {}
    return AssessmentRow(
        assessment_id=str(row["assessment_id"]),
        turn_id=str(row["turn_id"]),
        student_id=str(row["student_id"]),
        node_ref=str(row["node_ref"]),
        level=AssessmentLevel(str(row["level"])),
        correct_count=int(row["correct_count"]),
        total_count=int(row["total_count"]),
        answers={str(k): str(v) for k, v in answers.items()} if isinstance(answers, dict) else {},
        created_at=str(row["created_at"]),
    )


def replace_nodes(
    conn: sqlite3.Connection,
    *,
    turn_id: str,
    rows: list[AssessmentRow],
) -> list[AssessmentRow]:
    """同一回合内按节点替换：旧的判定删掉再写，避免重复提交堆证据。"""
    if not rows:
        return []
    conn.executemany(
        "DELETE FROM assessments WHERE turn_id = ? AND node_ref = ?",
        [(turn_id, row.node_ref) for row in rows],
    )
    conn.executemany(
        f"INSERT INTO assessments ({', '.join(_COLUMNS)}) "
        f"VALUES ({', '.join('?' for _ in _COLUMNS)})",
        [
            (
                row.assessment_id,
                row.turn_id,
                row.student_id,
                row.node_ref,
                str(row.level),
                row.correct_count,
                row.total_count,
                json.dumps(row.answers, ensure_ascii=False, sort_keys=True),
                row.created_at,
            )
            for row in rows
        ],
    )
    return list_for_turn(conn, turn_id)


def list_for_turn(conn: sqlite3.Connection, turn_id: str) -> list[AssessmentRow]:
    rows = conn.execute(
        f"SELECT {', '.join(_COLUMNS)} FROM assessments "
        "WHERE turn_id = ? ORDER BY node_ref",
        (turn_id,),
    ).fetchall()
    return [_to_row(row) for row in rows]


def count_for_turn(conn: sqlite3.Connection, turn_id: str) -> int:
    row = conn.execute(
        "SELECT COUNT(*) AS n FROM assessments WHERE turn_id = ?",
        (turn_id,),
    ).fetchone()
    return int(row["n"])
