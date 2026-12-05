from __future__ import annotations

import hashlib
import sqlite3
import uuid
from datetime import datetime, timezone

from scheduler.enums import TurnEvent
from scheduler.events import append_event_in_txn
from submissions import store
from submissions.enums import (
    MAX_CONTENT_CHARS,
    SUBMITTABLE_TURN_STATUSES,
    SubmissionErrorCode,
)
from submissions.errors import SubmissionError
from submissions.models import SubmissionRow


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _owned_turn(
    conn: sqlite3.Connection, turn_id: str, student_id: str
) -> sqlite3.Row:
    row = conn.execute(
        "SELECT turn_id, student_id, status FROM turns WHERE turn_id = ? AND student_id = ?",
        (turn_id, student_id),
    ).fetchone()
    if row is None:
        # 越权与不存在同码同文案：不泄露"这个回合存在但属于别人"。
        raise SubmissionError(
            SubmissionErrorCode.TURN_NOT_FOUND, f"turn {turn_id} not found"
        )
    return row


def _class_turn(
    conn: sqlite3.Connection, turn_id: str, teacher_id: str
) -> sqlite3.Row:
    row = conn.execute(
        "SELECT t.turn_id FROM turns t "
        "JOIN accounts a ON a.user_id = t.student_id "
        "JOIN classes c ON c.class_id = a.class_id "
        "WHERE t.turn_id = ? AND c.teacher_id = ?",
        (turn_id, teacher_id),
    ).fetchone()
    if row is None:
        raise SubmissionError(
            SubmissionErrorCode.TURN_NOT_FOUND, f"turn {turn_id} not found"
        )
    return row


def record_submission(
    conn: sqlite3.Connection,
    *,
    turn_id: str,
    student_id: str,
    content: str,
    node_ref: str | None = None,
    supersedes_id: str | None = None,
) -> SubmissionRow:
    """落一条提交物 + 一个 `WORK_SUBMITTED` 事件（同事务，由调用方提交）。"""
    text = content
    if not text.strip():
        raise SubmissionError(
            SubmissionErrorCode.TURN_NOT_READY, "content must not be blank"
        )
    if len(text) > MAX_CONTENT_CHARS:
        raise SubmissionError(
            SubmissionErrorCode.TURN_NOT_READY,
            f"content must be at most {MAX_CONTENT_CHARS} chars",
        )

    turn = _owned_turn(conn, turn_id, student_id)
    status = str(turn["status"])
    if status not in SUBMITTABLE_TURN_STATUSES:
        raise SubmissionError(
            SubmissionErrorCode.TURN_NOT_READY,
            f"turn is {status}; submit after the plan is ready",
        )

    if supersedes_id is not None:
        parent = conn.execute(
            "SELECT submission_id FROM submissions "
            "WHERE submission_id = ? AND turn_id = ? AND student_id = ?",
            (supersedes_id, turn_id, student_id),
        ).fetchone()
        if parent is None:
            raise SubmissionError(
                SubmissionErrorCode.TURN_NOT_FOUND,
                "revision parent not found in this turn",
            )
        child = conn.execute(
            "SELECT 1 FROM submissions WHERE supersedes_id = ? LIMIT 1",
            (supersedes_id,),
        ).fetchone()
        if child is not None:
            raise SubmissionError(
                SubmissionErrorCode.TURN_NOT_READY,
                "revision parent is not the latest submission",
            )

    created_at = _utc_now()
    submission_id = f"sub-{uuid.uuid4().hex}"
    digest = hashlib.sha256(text.encode("utf-8")).hexdigest()
    row = store.insert_submission(
        conn,
        submission_id=submission_id,
        turn_id=turn_id,
        student_id=student_id,
        node_ref=node_ref,
        content=text,
        content_sha256=digest,
        created_at=created_at,
        supersedes_id=supersedes_id,
    )
    row = next(
        item
        for item in store.list_for_turn(conn, turn_id)
        if item.submission_id == row.submission_id
    )
    append_event_in_txn(
        conn,
        turn_id,
        TurnEvent.WORK_SUBMITTED,
        {
            "submission_id": submission_id,
            "char_count": row.char_count,
            "node_ref": node_ref,
        },
    )
    return row


def list_for_student(
    conn: sqlite3.Connection, *, turn_id: str, student_id: str
) -> list[SubmissionRow]:
    try:
        _owned_turn(conn, turn_id, student_id)
        return store.list_for_turn(conn, turn_id)
    except sqlite3.Error as exc:
        raise SubmissionError(
            SubmissionErrorCode.STORAGE_UNAVAILABLE, "submissions unreadable"
        ) from exc


def list_for_teacher(
    conn: sqlite3.Connection, *, turn_id: str, teacher_id: str
) -> list[SubmissionRow]:
    try:
        _class_turn(conn, turn_id, teacher_id)
        return store.list_for_turn(conn, turn_id)
    except sqlite3.Error as exc:
        raise SubmissionError(
            SubmissionErrorCode.STORAGE_UNAVAILABLE, "submissions unreadable"
        ) from exc
