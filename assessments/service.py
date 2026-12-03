from __future__ import annotations

import sqlite3
import uuid
from datetime import datetime, timezone

from assessments import rules as rules_module
from assessments import store
from assessments.enums import (
    MAX_ANSWERS,
    ASSESSABLE_TURN_STATUSES,
    AssessmentErrorCode,
)
from assessments.errors import AssessmentError
from assessments.models import AssessmentRow, Judgement
from scheduler.enums import TurnEvent
from scheduler.events import append_event_in_txn


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _owned_turn(conn: sqlite3.Connection, turn_id: str, student_id: str) -> sqlite3.Row:
    row = conn.execute(
        "SELECT turn_id, student_id, status FROM turns WHERE turn_id = ? AND student_id = ?",
        (turn_id, student_id),
    ).fetchone()
    if row is None:
        # 越权与不存在同码同文案：不泄露"这个回合存在但属于别人"。
        raise AssessmentError(
            AssessmentErrorCode.TURN_NOT_FOUND, f"turn {turn_id} not found"
        )
    return row


def _class_turn(conn: sqlite3.Connection, turn_id: str, teacher_id: str) -> sqlite3.Row:
    row = conn.execute(
        "SELECT t.turn_id FROM turns t "
        "JOIN accounts a ON a.user_id = t.student_id "
        "JOIN classes c ON c.class_id = a.class_id "
        "WHERE t.turn_id = ? AND c.teacher_id = ?",
        (turn_id, teacher_id),
    ).fetchone()
    if row is None:
        raise AssessmentError(
            AssessmentErrorCode.TURN_NOT_FOUND, f"turn {turn_id} not found"
        )
    return row


def _validate_questions(answers: dict[str, str], rules: rules_module.PathRules) -> None:
    known = {question.id for question in rules.questions}
    unknown = sorted(qid for qid in answers if qid not in known)
    if unknown:
        raise AssessmentError(
            AssessmentErrorCode.UNKNOWN_QUESTION,
            f"unknown question id(s): {', '.join(unknown)}",
        )
    if len(answers) > MAX_ANSWERS:
        raise AssessmentError(
            AssessmentErrorCode.UNKNOWN_QUESTION,
            f"at most {MAX_ANSWERS} answers per submission",
        )


def record_assessment(
    conn: sqlite3.Connection,
    *,
    turn_id: str,
    student_id: str,
    answers: dict[str, str],
    rules: rules_module.PathRules | None = None,
) -> tuple[list[Judgement], list[AssessmentRow]]:
    """判定 + 落库 + 一个 `ASSESSMENT` 事件（同事务，由调用方提交）。

    返回 (判定明细, 落库行)：判定明细供路由层直接回显"哪题对/错"，
    落库行供列表端点复用，二者不要各自再算一遍。
    """
    resolved = rules or rules_module.load_rules()
    _validate_questions(answers, resolved)

    turn = _owned_turn(conn, turn_id, student_id)
    status = str(turn["status"])
    if status not in ASSESSABLE_TURN_STATUSES:
        raise AssessmentError(
            AssessmentErrorCode.TURN_NOT_READY,
            f"turn is {status}; assessment is not allowed",
        )

    judgements = rules_module.judge(answers, resolved)
    created_at = _utc_now()
    rows = [
        AssessmentRow(
            assessment_id=f"as-{uuid.uuid4().hex}",
            turn_id=turn_id,
            student_id=student_id,
            node_ref=judgement.node_ref,
            level=judgement.level,
            correct_count=judgement.correct,
            total_count=judgement.total,
            answers={
                item.question_id: item.answer
                for item in judgement.questions
                if item.answer
            },
            created_at=created_at,
        )
        for judgement in judgements
    ]
    stored = store.replace_nodes(conn, turn_id=turn_id, rows=rows)
    append_event_in_txn(
        conn,
        turn_id,
        TurnEvent.ASSESSMENT,
        {
            "assessment_ids": [row.assessment_id for row in stored],
            "node_count": len(stored),
        },
    )
    return judgements, stored


def list_for_student(
    conn: sqlite3.Connection, *, turn_id: str, student_id: str
) -> list[AssessmentRow]:
    try:
        _owned_turn(conn, turn_id, student_id)
        return store.list_for_turn(conn, turn_id)
    except sqlite3.Error as exc:
        raise AssessmentError(
            AssessmentErrorCode.STORAGE_UNAVAILABLE, "assessments unreadable"
        ) from exc


def list_for_teacher(
    conn: sqlite3.Connection, *, turn_id: str, teacher_id: str
) -> list[AssessmentRow]:
    try:
        _class_turn(conn, turn_id, teacher_id)
        return store.list_for_turn(conn, turn_id)
    except sqlite3.Error as exc:
        raise AssessmentError(
            AssessmentErrorCode.STORAGE_UNAVAILABLE, "assessments unreadable"
        ) from exc
