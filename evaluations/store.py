from __future__ import annotations

import json
import sqlite3

from evaluations.enums import EvaluationSource, EvaluationState
from evaluations.models import EvaluationRow

_COLUMNS = (
    "evaluation_id, turn_id, state, source, score, comment, feedback, "
    "evidence_refs, evidence_pins, invalidated_reason, created_by, created_at, updated_at, "
    "confirmed_by, confirmed_at, degraded, degrade_reason, evidence_hit_rate, "
    "ai_score"
)


def _to_row(row: sqlite3.Row) -> EvaluationRow:
    raw_refs = row["evidence_refs"]
    try:
        parsed = json.loads(str(raw_refs)) if raw_refs else []
    except ValueError:
        parsed = []
    refs = [str(item) for item in parsed] if isinstance(parsed, list) else []
    raw_pins = row["evidence_pins"]
    try:
        parsed_pins = json.loads(str(raw_pins)) if raw_pins else []
    except ValueError:
        parsed_pins = []
    pins = (
        [
            {str(key): str(value) for key, value in item.items()}
            for item in parsed_pins
            if isinstance(item, dict)
        ]
        if isinstance(parsed_pins, list)
        else []
    )
    return EvaluationRow(
        evaluation_id=str(row["evaluation_id"]),
        turn_id=str(row["turn_id"]),
        state=EvaluationState(str(row["state"])),
        source=EvaluationSource(str(row["source"])),
        score=None if row["score"] is None else int(row["score"]),
        comment=None if row["comment"] is None else str(row["comment"]),
        feedback=None if row["feedback"] is None else str(row["feedback"]),
        evidence_refs=refs,
        evidence_pins=pins,
        invalidated_reason=None
        if row["invalidated_reason"] is None
        else str(row["invalidated_reason"]),
        created_by=str(row["created_by"]),
        created_at=str(row["created_at"]),
        updated_at=str(row["updated_at"]),
        confirmed_by=None
        if row["confirmed_by"] is None
        else str(row["confirmed_by"]),
        confirmed_at=None
        if row["confirmed_at"] is None
        else str(row["confirmed_at"]),
        degraded=bool(row["degraded"]),
        degrade_reason=None
        if row["degrade_reason"] is None
        else str(row["degrade_reason"]),
        evidence_hit_rate=None
        if row["evidence_hit_rate"] is None
        else float(row["evidence_hit_rate"]),
        ai_score=None if row["ai_score"] is None else int(row["ai_score"]),
    )


def insert_evaluation(
    conn: sqlite3.Connection,
    *,
    evaluation_id: str,
    turn_id: str,
    state: EvaluationState,
    source: EvaluationSource,
    score: int | None,
    comment: str | None,
    feedback: str | None,
    evidence_refs: list[str],
    evidence_pins: list[dict[str, str]] | None = None,
    invalidated_reason: str | None,
    created_by: str,
    created_at: str,
    confirmed_by: str | None = None,
    confirmed_at: str | None = None,
    degraded: bool = False,
    degrade_reason: str | None = None,
    evidence_hit_rate: float | None = None,
    ai_score: int | None = None,
) -> EvaluationRow:
    conn.execute(
        "INSERT INTO evaluations ("
        "evaluation_id, turn_id, state, source, score, comment, feedback, "
        "evidence_refs, evidence_pins, invalidated_reason, created_by, created_at, updated_at, "
        "confirmed_by, confirmed_at, degraded, degrade_reason, evidence_hit_rate, "
        "ai_score"
        ") VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            evaluation_id,
            turn_id,
            str(state),
            str(source),
            score,
            comment,
            feedback,
            json.dumps(evidence_refs, ensure_ascii=False),
            json.dumps(evidence_pins or [], ensure_ascii=False),
            invalidated_reason,
            created_by,
            created_at,
            created_at,
            confirmed_by,
            confirmed_at,
            1 if degraded else 0,
            degrade_reason,
            evidence_hit_rate,
            ai_score,
        ),
    )
    row = get_evaluation(conn, evaluation_id)
    assert row is not None, "inserted evaluation must be readable"
    return row


def get_evaluation(
    conn: sqlite3.Connection, evaluation_id: str
) -> EvaluationRow | None:
    row = conn.execute(
        f"SELECT {_COLUMNS} FROM evaluations WHERE evaluation_id = ?",
        (evaluation_id,),
    ).fetchone()
    return None if row is None else _to_row(row)


def get_for_teacher(
    conn: sqlite3.Connection, evaluation_id: str, teacher_id: str
) -> EvaluationRow | None:
    """只在"该回合属于本教师班级"时返回，越权一律当作不存在。"""
    row = conn.execute(
        "SELECT e.evaluation_id, e.turn_id, e.state, e.source, e.score, "
        "e.comment, e.feedback, e.evidence_refs, e.evidence_pins, e.invalidated_reason, "
        "e.created_by, e.created_at, e.updated_at, e.confirmed_by, "
        "e.confirmed_at, e.degraded, e.degrade_reason, e.evidence_hit_rate, "
        "e.ai_score "
        "FROM evaluations e "
        "JOIN turns t ON t.turn_id = e.turn_id "
        "JOIN accounts a ON a.user_id = t.student_id "
        "JOIN classes c ON c.class_id = a.class_id "
        "WHERE e.evaluation_id = ? AND c.teacher_id = ?",
        (evaluation_id, teacher_id),
    ).fetchone()
    return None if row is None else _to_row(row)


def list_for_teacher(
    conn: sqlite3.Connection,
    teacher_id: str,
    *,
    class_id: str | None,
    include_invalidated: bool,
    limit: int = 100,
) -> list[EvaluationRow]:
    clauses = ["c.teacher_id = ?"]
    params: list[object] = [teacher_id]
    if class_id is not None:
        clauses.append("a.class_id = ?")
        params.append(class_id)
    if not include_invalidated:
        clauses.append("e.state <> 'invalidated'")
    params.append(limit)
    rows = conn.execute(
        "SELECT e.evaluation_id, e.turn_id, e.state, e.source, e.score, "
        "e.comment, e.feedback, e.evidence_refs, e.evidence_pins, e.invalidated_reason, "
        "e.created_by, e.created_at, e.updated_at, e.confirmed_by, "
        "e.confirmed_at, e.degraded, e.degrade_reason, e.evidence_hit_rate, "
        "e.ai_score "
        "FROM evaluations e "
        "JOIN turns t ON t.turn_id = e.turn_id "
        "JOIN accounts a ON a.user_id = t.student_id "
        "JOIN classes c ON c.class_id = a.class_id "
        f"WHERE {' AND '.join(clauses)} "
        "ORDER BY e.created_at DESC, e.evaluation_id DESC LIMIT ?",
        tuple(params),
    ).fetchall()
    return [_to_row(row) for row in rows]


def get_visible_for_student(
    conn: sqlite3.Connection, turn_id: str, student_id: str
) -> EvaluationRow | None:
    """学生可见性：只有 confirmed 且回属于自己的回合才返回。"""
    row = conn.execute(
        "SELECT e.evaluation_id, e.turn_id, e.state, e.source, e.score, "
        "e.comment, e.feedback, e.evidence_refs, e.evidence_pins, e.invalidated_reason, "
        "e.created_by, e.created_at, e.updated_at, e.confirmed_by, "
        "e.confirmed_at, e.degraded, e.degrade_reason, e.evidence_hit_rate, "
        "e.ai_score "
        "FROM evaluations e "
        "JOIN turns t ON t.turn_id = e.turn_id "
        "WHERE e.turn_id = ? AND t.student_id = ? AND e.state = 'confirmed' "
        "ORDER BY e.confirmed_at DESC LIMIT 1",
        (turn_id, student_id),
    ).fetchone()
    return None if row is None else _to_row(row)


def class_of_evaluation(conn: sqlite3.Connection, evaluation_id: str) -> str | None:
    """评价所属班级（用于熔断作用域），找不到时返回 None。"""
    row = conn.execute(
        "SELECT a.class_id AS class_id FROM evaluations e "
        "JOIN turns t ON t.turn_id = e.turn_id "
        "JOIN accounts a ON a.user_id = t.student_id "
        "WHERE e.evaluation_id = ?",
        (evaluation_id,),
    ).fetchone()
    return None if row is None else str(row["class_id"])


def reject_evaluation(
    conn: sqlite3.Connection,
    evaluation_id: str,
    *,
    reason: str,
    note: str | None,
    rejected_at: str,
) -> EvaluationRow:
    """教师驳回 AI 草稿：只允许从 draft 出发，其余状态交由调用方判 409。

    `invalidated_reason` 存固定的机器码（`teacher_rejected`），教师填写的
    具体理由进 `comment`——这样统计口径稳定，又不丢原始说明。
    """
    conn.execute(
        "UPDATE evaluations SET state = 'invalidated', "
        "invalidated_reason = ?, comment = COALESCE(?, comment), updated_at = ? "
        "WHERE evaluation_id = ? AND state = 'draft'",
        (reason, note, rejected_at, evaluation_id),
    )
    row = get_evaluation(conn, evaluation_id)
    if row is None:
        raise LookupError(evaluation_id)
    return row


def summary_for_class(conn: sqlite3.Connection, class_id: str) -> dict[str, float | int | None]:
    """班级维度的评价汇总：三态计数 + 批改差异率（口径与 B4 一致）。"""
    rows = conn.execute(
        "SELECT e.state AS state, e.degraded AS degraded, "
        "e.ai_score AS ai_score, e.score AS score "
        "FROM evaluations e "
        "JOIN turns t ON t.turn_id = e.turn_id "
        "JOIN accounts a ON a.user_id = t.student_id "
        "WHERE a.class_id = ?",
        (class_id,),
    ).fetchall()
    counts = {"draft": 0, "confirmed": 0, "invalidated": 0}
    degraded = 0
    diffs: list[int] = []
    for row in rows:
        state = str(row["state"])
        if state in counts:
            counts[state] += 1
        if int(row["degraded"] or 0) == 1:
            degraded += 1
        if state == "confirmed" and row["ai_score"] is not None and row["score"] is not None:
            diffs.append(int(row["score"]) - int(row["ai_score"]))
    mean_abs = (
        round(sum(abs(item) for item in diffs) / len(diffs), 2) if diffs else None
    )
    hits = sum(1 for item in diffs if abs(item) <= 10)
    return {
        "total": len(rows),
        "draft": counts["draft"],
        "confirmed": counts["confirmed"],
        "invalidated": counts["invalidated"],
        "degraded": degraded,
        "mean_abs_diff": mean_abs,
        "hit_rate": round(hits / len(diffs), 3) if diffs else None,
    }


def confirm_evaluation(
    conn: sqlite3.Connection,
    evaluation_id: str,
    *,
    score: int,
    comment: str | None,
    feedback: str | None,
    confirmed_by: str,
    confirmed_at: str,
) -> EvaluationRow:
    conn.execute(
        "UPDATE evaluations SET state = 'confirmed', score = ?, "
        "comment = COALESCE(?, comment), feedback = COALESCE(?, feedback), "
        "confirmed_by = ?, confirmed_at = ?, updated_at = ? "
        "WHERE evaluation_id = ? AND state = 'draft'",
        (
            score,
            comment,
            feedback,
            confirmed_by,
            confirmed_at,
            confirmed_at,
            evaluation_id,
        ),
    )
    row = get_evaluation(conn, evaluation_id)
    assert row is not None, "confirmed evaluation must be readable"
    return row


def count_evaluations(conn: sqlite3.Connection, turn_id: str) -> int:
    row = conn.execute(
        "SELECT COUNT(*) AS total FROM evaluations WHERE turn_id = ?",
        (turn_id,),
    ).fetchone()
    return 0 if row is None else int(row["total"])
