from __future__ import annotations

import sqlite3
import uuid


from plan_version.enums import ContentState, PlanVersionSource, PlanVersionStatus
from plan_version.models import PlanVersionRecord

_COLUMNS = (
    "version_id, turn_id, version, status, source, plan_content, content_state, "
    "reason, created_by, created_at, applied_at, superseded_by, rebased_from"
)


def _to_record(row: sqlite3.Row) -> PlanVersionRecord:
    return PlanVersionRecord(
        version_id=str(row["version_id"]),
        turn_id=str(row["turn_id"]),
        version=int(row["version"]),
        status=PlanVersionStatus(row["status"]),
        source=PlanVersionSource(row["source"]),
        plan_content=str(row["plan_content"]),
        content_state=ContentState(row["content_state"]),
        reason=None if row["reason"] is None else str(row["reason"]),
        created_by=str(row["created_by"]),
        created_at=str(row["created_at"]),
        applied_at=None if row["applied_at"] is None else str(row["applied_at"]),
        superseded_by=(
            None if row["superseded_by"] is None else int(row["superseded_by"])
        ),
        rebased_from=(
            None if row["rebased_from"] is None else int(row["rebased_from"])
        ),
    )


def get_turn(conn: sqlite3.Connection, turn_id: str) -> sqlite3.Row | None:
    return conn.execute(
        "SELECT turn_id, student_id, topic, status, seq, plan_version "
        "FROM turns WHERE turn_id = ?",
        (turn_id,),
    ).fetchone()


def list_versions(
    conn: sqlite3.Connection, turn_id: str
) -> list[PlanVersionRecord]:
    rows = conn.execute(
        f"SELECT {_COLUMNS} FROM plan_versions WHERE turn_id = ? "
        "ORDER BY version DESC",
        (turn_id,),
    ).fetchall()
    return [_to_record(row) for row in rows]


def get_version(
    conn: sqlite3.Connection, turn_id: str, version: int
) -> PlanVersionRecord | None:
    row = conn.execute(
        f"SELECT {_COLUMNS} FROM plan_versions WHERE turn_id = ? AND version = ?",
        (turn_id, version),
    ).fetchone()
    return None if row is None else _to_record(row)


def get_pending(
    conn: sqlite3.Connection, turn_id: str
) -> PlanVersionRecord | None:
    row = conn.execute(
        f"SELECT {_COLUMNS} FROM plan_versions WHERE turn_id = ? "
        "AND status = 'pending' ORDER BY version DESC LIMIT 1",
        (turn_id,),
    ).fetchone()
    return None if row is None else _to_record(row)


def next_version(conn: sqlite3.Connection, turn_id: str) -> int:
    row = conn.execute(
        "SELECT COALESCE(MAX(version), 0) AS n FROM plan_versions "
        "WHERE turn_id = ?",
        (turn_id,),
    ).fetchone()
    return 1 if row is None or row["n"] is None else int(row["n"]) + 1


def insert_version(
    conn: sqlite3.Connection,
    *,
    turn_id: str,
    version: int,
    status: PlanVersionStatus,
    source: PlanVersionSource,
    plan_content: str,
    content_state: ContentState,
    reason: str | None,
    created_by: str,
    created_at: str,
    applied_at: str | None = None,
    superseded_by: int | None = None,
    rebased_from: int | None = None,
) -> PlanVersionRecord:
    version_id = str(uuid.uuid4())
    conn.execute(
        "INSERT INTO plan_versions (version_id, turn_id, version, status, source, "
        "plan_content, content_state, reason, created_by, created_at, applied_at, "
        "superseded_by, rebased_from) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            version_id,
            turn_id,
            version,
            str(status),
            str(source),
            plan_content,
            str(content_state),
            reason,
            created_by,
            created_at,
            applied_at,
            superseded_by,
            rebased_from,
        ),
    )
    row = conn.execute(
        f"SELECT {_COLUMNS} FROM plan_versions WHERE version_id = ?",
        (version_id,),
    ).fetchone()
    return _to_record(row)


def mark_superseded(
    conn: sqlite3.Connection, turn_id: str, superseded_by: int
) -> int:
    cursor = conn.execute(
        "UPDATE plan_versions SET status = 'superseded', superseded_by = ? "
        "WHERE turn_id = ? AND status = 'pending'",
        (superseded_by, turn_id),
    )
    return int(cursor.rowcount)


def apply_pending(
    conn: sqlite3.Connection, turn_id: str, version: int, applied_at: str
) -> int:
    cursor = conn.execute(
        "UPDATE plan_versions SET status = 'applied', applied_at = ? "
        "WHERE turn_id = ? AND version = ? AND status = 'pending'",
        (applied_at, turn_id, version),
    )
    return int(cursor.rowcount)


def set_turn_pointer(
    conn: sqlite3.Connection, turn_id: str, version: int
) -> int:
    cursor = conn.execute(
        "UPDATE turns SET plan_version = ? WHERE turn_id = ?",
        (version, turn_id),
    )
    return int(cursor.rowcount)
