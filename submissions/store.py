from __future__ import annotations

import sqlite3

from submissions.models import SubmissionRow

_COLUMNS = (
    "submission_id",
    "turn_id",
    "student_id",
    "node_ref",
    "content",
    "content_sha256",
    "char_count",
    "created_at",
)


def _to_row(row: sqlite3.Row) -> SubmissionRow:
    return SubmissionRow(
        submission_id=str(row["submission_id"]),
        turn_id=str(row["turn_id"]),
        student_id=str(row["student_id"]),
        node_ref=None if row["node_ref"] is None else str(row["node_ref"]),
        content=str(row["content"]),
        content_sha256=str(row["content_sha256"]),
        char_count=int(row["char_count"]),
        created_at=str(row["created_at"]),
    )


def insert_submission(
    conn: sqlite3.Connection,
    *,
    submission_id: str,
    turn_id: str,
    student_id: str,
    node_ref: str | None,
    content: str,
    content_sha256: str,
    created_at: str,
) -> SubmissionRow:
    conn.execute(
        f"INSERT INTO submissions ({', '.join(_COLUMNS)}) "
        f"VALUES ({', '.join('?' for _ in _COLUMNS)})",
        (
            submission_id,
            turn_id,
            student_id,
            node_ref,
            content,
            content_sha256,
            len(content),
            created_at,
        ),
    )
    row = conn.execute(
        f"SELECT {', '.join(_COLUMNS)} FROM submissions WHERE submission_id = ?",
        (submission_id,),
    ).fetchone()
    assert row is not None
    return _to_row(row)


def list_for_turn(conn: sqlite3.Connection, turn_id: str) -> list[SubmissionRow]:
    rows = conn.execute(
        f"SELECT {', '.join(_COLUMNS)} FROM submissions "
        "WHERE turn_id = ? ORDER BY created_at, submission_id",
        (turn_id,),
    ).fetchall()
    return [_to_row(row) for row in rows]


def count_for_turn(conn: sqlite3.Connection, turn_id: str) -> int:
    row = conn.execute(
        "SELECT COUNT(*) AS n FROM submissions WHERE turn_id = ?",
        (turn_id,),
    ).fetchone()
    return int(row["n"])
