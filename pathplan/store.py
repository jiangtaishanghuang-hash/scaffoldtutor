from __future__ import annotations

import json
import sqlite3

from pathplan.models import PathActionItem, PathAdjustmentRow

_COLUMNS = (
    "adjustment_id, turn_id, version, state, actions, summary_snapshot, preference_snapshot, "
    "created_by, created_at, decided_by, decided_at, note"
)


def _actions_from_json(raw: str) -> tuple[PathActionItem, ...]:
    try:
        items = json.loads(raw)
    except json.JSONDecodeError:
        return ()
    if not isinstance(items, list):
        return ()
    result: list[PathActionItem] = []
    for item in items:
        if not isinstance(item, dict):
            continue
        result.append(
            PathActionItem(
                node_ref=str(item.get("node_ref", "")),
                title=item.get("title") if isinstance(item.get("title"), str) else None,
                action=str(item.get("action", "")),
                level=str(item.get("level", "")),
                reason=str(item.get("reason", "")),
            )
        )
    return tuple(result)


def _to_row(row: sqlite3.Row) -> PathAdjustmentRow:
    try:
        snapshot = json.loads(row["summary_snapshot"])
    except json.JSONDecodeError:
        snapshot = {}
    return PathAdjustmentRow(
        adjustment_id=row["adjustment_id"],
        turn_id=row["turn_id"],
        version=int(row["version"]),
        state=str(row["state"]),
        actions=_actions_from_json(row["actions"]),
        summary_snapshot=snapshot if isinstance(snapshot, dict) else {},
        preference_snapshot=_preference_snapshot_from_json(row["preference_snapshot"]),
        created_by=row["created_by"],
        created_at=row["created_at"],
        decided_by=row["decided_by"],
        decided_at=row["decided_at"],
        note=row["note"],
    )


def _preference_snapshot_from_json(raw: str) -> dict[str, object]:
    try:
        snapshot = json.loads(raw)
    except (json.JSONDecodeError, TypeError):
        return {}
    return snapshot if isinstance(snapshot, dict) else {}


def next_version(conn: sqlite3.Connection, turn_id: str) -> int:
    row = conn.execute(
        "SELECT COALESCE(MAX(version), 0) AS v FROM path_adjustments WHERE turn_id = ?",
        (turn_id,),
    ).fetchone()
    return int(row["v"]) + 1


def insert_adjustment(
    conn: sqlite3.Connection,
    *,
    adjustment_id: str,
    turn_id: str,
    version: int,
    actions: tuple[PathActionItem, ...],
    summary_snapshot: dict[str, str],
    preference_snapshot: dict[str, object],
    created_by: str,
    created_at: str,
) -> PathAdjustmentRow:
    payload = [
        {
            "node_ref": item.node_ref,
            "title": item.title,
            "action": str(item.action),
            "level": item.level,
            "reason": item.reason,
        }
        for item in actions
    ]
    conn.execute(
        "INSERT INTO path_adjustments "
        "(adjustment_id, turn_id, version, state, actions, summary_snapshot, "
        " preference_snapshot, created_by, created_at) "
        "VALUES (?, ?, ?, 'proposed', ?, ?, ?, ?, ?)",
        (
            adjustment_id,
            turn_id,
            version,
            json.dumps(payload, ensure_ascii=False),
            json.dumps(summary_snapshot, ensure_ascii=False, sort_keys=True),
            json.dumps(preference_snapshot, ensure_ascii=False, sort_keys=True),
            created_by,
            created_at,
        ),
    )
    return get_adjustment(conn, adjustment_id)


def get_adjustment(conn: sqlite3.Connection, adjustment_id: str) -> PathAdjustmentRow:
    row = conn.execute(
        f"SELECT {_COLUMNS} FROM path_adjustments WHERE adjustment_id = ?",
        (adjustment_id,),
    ).fetchone()
    if row is None:
        raise KeyError(adjustment_id)
    return _to_row(row)


def list_for_turn(conn: sqlite3.Connection, turn_id: str) -> list[PathAdjustmentRow]:
    rows = conn.execute(
        f"SELECT {_COLUMNS} FROM path_adjustments WHERE turn_id = ? "
        "ORDER BY version DESC",
        (turn_id,),
    ).fetchall()
    return [_to_row(row) for row in rows]


def mark_decided(
    conn: sqlite3.Connection,
    *,
    adjustment_id: str,
    state: str,
    decided_by: str,
    decided_at: str,
    note: str | None,
) -> PathAdjustmentRow:
    conn.execute(
        "UPDATE path_adjustments SET state = ?, decided_by = ?, decided_at = ?, "
        "note = COALESCE(?, note) WHERE adjustment_id = ? AND state = 'proposed'",
        (state, decided_by, decided_at, note, adjustment_id),
    )
    return get_adjustment(conn, adjustment_id)


def get_by_version(
    conn: sqlite3.Connection, turn_id: str, version: int
) -> PathAdjustmentRow | None:
    row = conn.execute(
        f"SELECT {_COLUMNS} FROM path_adjustments WHERE turn_id = ? AND version = ?",
        (turn_id, version),
    ).fetchone()
    return None if row is None else _to_row(row)


def latest_versions(
    conn: sqlite3.Connection, turn_id: str
) -> list[PathAdjustmentRow]:
    """按版本倒序，最多两条：差异只需要"这一版 vs 上一版"。"""
    return list_for_turn(conn, turn_id)[:2]
