from __future__ import annotations

import sqlite3
import uuid


from plan_version.enums import ContentState, PlanVersionSource, PlanVersionStatus
from plan_version.models import GateRecord, PlanVersionRecord, StepRecord

_COLUMNS = (
    "version_id, turn_id, version, status, source, plan_content, content_state, "
    "reason, created_by, created_at, applied_at, superseded_by, rebased_from"
)

_STEP_COLUMNS = "step_id, turn_id, node_ref, status, order_no, created_at"
_GATE_COLUMNS = "gate_id, turn_id, state, order_no, submitted_at, payload_ref"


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


def void_pending(
    conn: sqlite3.Connection, turn_id: str, superseded_by: int
) -> int:
    """教师驳回时作废待生效版本：不保留 pending，避免后续放行误用。"""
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


def _to_step(row: sqlite3.Row) -> StepRecord:
    return StepRecord(
        step_id=str(row["step_id"]),
        turn_id=str(row["turn_id"]),
        node_ref=None if row["node_ref"] is None else str(row["node_ref"]),
        status=str(row["status"]),
        order_no=int(row["order_no"]),
        created_at=str(row["created_at"]),
    )


def _to_gate(row: sqlite3.Row) -> GateRecord:
    return GateRecord(
        gate_id=str(row["gate_id"]),
        turn_id=str(row["turn_id"]),
        state=str(row["state"]),
        order_no=int(row["order_no"]),
        submitted_at=None if row["submitted_at"] is None else str(row["submitted_at"]),
        payload_ref=None if row["payload_ref"] is None else str(row["payload_ref"]),
    )


def list_steps(conn: sqlite3.Connection, turn_id: str) -> list[StepRecord]:
    rows = conn.execute(
        f"SELECT {_STEP_COLUMNS} FROM steps WHERE turn_id = ? ORDER BY order_no",
        (turn_id,),
    ).fetchall()
    return [_to_step(row) for row in rows]


def count_steps(conn: sqlite3.Connection, turn_id: str) -> int:
    row = conn.execute(
        "SELECT COUNT(*) AS n FROM steps WHERE turn_id = ?", (turn_id,)
    ).fetchone()
    return 0 if row is None else int(row["n"])


def count_steps_not_pending(conn: sqlite3.Connection, turn_id: str) -> int:
    row = conn.execute(
        "SELECT COUNT(*) AS n FROM steps "
        "WHERE turn_id = ? AND status <> 'PENDING'",
        (turn_id,),
    ).fetchone()
    return 0 if row is None else int(row["n"])


def has_step_progress_event(conn: sqlite3.Connection, turn_id: str) -> bool:
    row = conn.execute(
        "SELECT 1 FROM events WHERE turn_id = ? "
        "AND type IN ('STEP_STARTED', 'STEP_COMPLETED') LIMIT 1",
        (turn_id,),
    ).fetchone()
    return row is not None


def can_rebuild_steps(conn: sqlite3.Connection, turn_id: str) -> bool:
    """F-A：只有“执行图已材料化但一步都没开始”的回合允许重建。"""
    if count_steps(conn, turn_id) == 0:
        return False
    if count_steps_not_pending(conn, turn_id) > 0:
        return False
    return not has_step_progress_event(conn, turn_id)


def insert_step(
    conn: sqlite3.Connection,
    *,
    turn_id: str,
    node_ref: str,
    order_no: int,
    created_at: str,
    step_id: str | None = None,
    status: str = "PENDING",
) -> StepRecord:
    identifier = step_id or str(uuid.uuid4())
    conn.execute(
        "INSERT INTO steps (step_id, turn_id, node_ref, status, order_no, created_at) "
        "VALUES (?, ?, ?, ?, ?, ?)",
        (identifier, turn_id, node_ref, status, order_no, created_at),
    )
    row = conn.execute(
        f"SELECT {_STEP_COLUMNS} FROM steps WHERE step_id = ?", (identifier,)
    ).fetchone()
    return _to_step(row)


def delete_steps(conn: sqlite3.Connection, turn_id: str) -> int:
    cursor = conn.execute("DELETE FROM steps WHERE turn_id = ?", (turn_id,))
    return int(cursor.rowcount)


def list_gates(conn: sqlite3.Connection, turn_id: str) -> list[GateRecord]:
    rows = conn.execute(
        f"SELECT {_GATE_COLUMNS} FROM gates WHERE turn_id = ? ORDER BY order_no",
        (turn_id,),
    ).fetchall()
    return [_to_gate(row) for row in rows]


def count_gates(conn: sqlite3.Connection, turn_id: str) -> int:
    row = conn.execute(
        "SELECT COUNT(*) AS n FROM gates WHERE turn_id = ?", (turn_id,)
    ).fetchone()
    return 0 if row is None else int(row["n"])


def insert_gate(
    conn: sqlite3.Connection,
    *,
    turn_id: str,
    gate_id: str,
    order_no: int,
    state: str = "PENDING_GATE",
    submitted_at: str | None = None,
    payload_ref: str | None = None,
) -> GateRecord:
    conn.execute(
        "INSERT INTO gates (gate_id, turn_id, state, order_no, submitted_at, "
        "payload_ref) VALUES (?, ?, ?, ?, ?, ?)",
        (gate_id, turn_id, state, order_no, submitted_at, payload_ref),
    )
    row = conn.execute(
        f"SELECT {_GATE_COLUMNS} FROM gates WHERE gate_id = ?", (gate_id,)
    ).fetchone()
    return _to_gate(row)
