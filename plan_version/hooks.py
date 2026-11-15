from __future__ import annotations

import sqlite3
from collections.abc import Mapping

from plan_version.apply import maybe_apply_pending
from plan_version.bootstrap import bootstrap_initial_version
from plan_version.enums import ApplyReason
from plan_version.models import ApplyOutcome

_BOOTSTRAP_EVENTS = frozenset({"PLAN_VALIDATED"})
_APPLY_EVENTS = frozenset({"STEP_COMPLETED", "GATE_RESOLVED"})
_MISSING_STORAGE_MARKERS = ("no such table", "no such column")


def _is_missing_storage(exc: sqlite3.OperationalError) -> bool:
    message = str(exc).lower()
    return any(marker in message for marker in _MISSING_STORAGE_MARKERS)


def _skipped(turn_id: str) -> ApplyOutcome:
    return ApplyOutcome(
        turn_id=turn_id,
        applied=False,
        version=None,
        previous_version=None,
        reason=ApplyReason.STORAGE_SKIPPED,
    )


def after_event(
    conn: sqlite3.Connection,
    turn_id: str,
    event_type: str,
    payload: Mapping[str, object],
) -> ApplyOutcome | None:
    name = str(event_type)
    if name not in _BOOTSTRAP_EVENTS and name not in _APPLY_EVENTS:
        return None
    try:
        if name in _BOOTSTRAP_EVENTS:
            return bootstrap_initial_version(conn, turn_id, payload)
        return maybe_apply_pending(conn, turn_id)
    except sqlite3.OperationalError as exc:
        if _is_missing_storage(exc):
            return _skipped(turn_id)
        raise