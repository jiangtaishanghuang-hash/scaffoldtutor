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
    "supersedes_id",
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
        supersedes_id=None
        if row["supersedes_id"] is None
        else str(row["supersedes_id"]),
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
    supersedes_id: str | None = None,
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
            supersedes_id,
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
    submissions = [_to_row(row) for row in rows]
    by_id = {row.submission_id: row for row in submissions}
    revisions: dict[str, int] = {}
    for row in submissions:
        revision_no = 1
        parent_id = row.supersedes_id
        visited = {row.submission_id}
        while parent_id is not None and parent_id in by_id and parent_id not in visited:
            visited.add(parent_id)
            revision_no += 1
            parent_id = by_id[parent_id].supersedes_id
        revisions[row.submission_id] = revision_no
    return [
        SubmissionRow(
            submission_id=row.submission_id,
            turn_id=row.turn_id,
            student_id=row.student_id,
            node_ref=row.node_ref,
            content=row.content,
            content_sha256=row.content_sha256,
            char_count=row.char_count,
            created_at=row.created_at,
            supersedes_id=row.supersedes_id,
            revision_no=revisions[row.submission_id],
        )
        for row in submissions
    ]


def count_for_turn(conn: sqlite3.Connection, turn_id: str) -> int:
    row = conn.execute(
        "SELECT COUNT(*) AS n FROM submissions WHERE turn_id = ?",
        (turn_id,),
    ).fetchone()
    return int(row["n"])
