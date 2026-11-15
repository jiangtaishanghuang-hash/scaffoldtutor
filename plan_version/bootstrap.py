from __future__ import annotations

import json
import sqlite3
from collections.abc import Mapping
from datetime import datetime, timezone

from plan_version import store
from plan_version.enums import ApplyReason, ContentState, PlanVersionSource, PlanVersionStatus
from plan_version.models import ApplyOutcome


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _encode(payload: Mapping[str, object]) -> tuple[str, ContentState]:
    nodes = payload.get("nodes")
    dependencies = payload.get("dependencies")
    if isinstance(nodes, list) and isinstance(dependencies, list):
        content = {
            "plan_id": payload.get("plan_id"),
            "nodes": nodes,
            "dependencies": dependencies,
        }
        return json.dumps(content, ensure_ascii=False), ContentState.COMPLETE
    metadata = {
        "plan_id": payload.get("plan_id"),
        "nodes": [],
        "dependencies": [],
    }
    return json.dumps(metadata, ensure_ascii=False), ContentState.METADATA_ONLY


def bootstrap_initial_version(
    conn: sqlite3.Connection,
    turn_id: str,
    payload: Mapping[str, object],
) -> ApplyOutcome:
    try:
        existing = store.list_versions(conn, turn_id)
        turn = store.get_turn(conn, turn_id)
    except sqlite3.OperationalError:
        return ApplyOutcome(
            turn_id=turn_id,
            applied=False,
            version=None,
            previous_version=None,
            reason=ApplyReason.STORAGE_SKIPPED,
        )
    if turn is None:
        return ApplyOutcome(
            turn_id=turn_id,
            applied=False,
            version=None,
            previous_version=None,
            reason=ApplyReason.TURN_ABSENT,
        )
    pointer = None if turn["plan_version"] is None else int(turn["plan_version"])
    if existing or pointer is not None:
        return ApplyOutcome(
            turn_id=turn_id,
            applied=False,
            version=None,
            previous_version=pointer,
            reason=ApplyReason.ALREADY_APPLIED,
        )

    plan_content, content_state = _encode(payload)
    now = _utc_now()
    store.insert_version(
        conn,
        turn_id=turn_id,
        version=1,
        status=PlanVersionStatus.APPLIED,
        source=PlanVersionSource.INITIAL,
        plan_content=plan_content,
        content_state=content_state,
        reason=None,
        created_by="system",
        created_at=now,
        applied_at=now,
    )
    if store.set_turn_pointer(conn, turn_id, 1) != 1:
        raise sqlite3.Error(
            f"turn pointer update affected an unexpected number of rows: {turn_id}"
        )
    return ApplyOutcome(
        turn_id=turn_id,
        applied=True,
        version=1,
        previous_version=None,
        reason=ApplyReason.APPLIED,
    )