from __future__ import annotations

import sqlite3
import uuid
from dataclasses import replace
from datetime import datetime, timezone

from assessments import rules as rules_module
from api.preferences_service import get_preferences
from pathplan import diff, planner, store
from pathplan.apply import build_personalized_plan
from pathplan.enums import PathAdjustmentState, PathErrorCode
from pathplan.errors import PathError
from pathplan.models import PathActionItem, PathAdjustmentRow
from progress import service as progress_service
from plan_version.errors import PlanVersionError
from scheduler.enums import TurnEvent
from scheduler.events import append_event_in_txn
from plan.schema import Plan
from plan_version import service as plan_version_service


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _owned_turn(conn: sqlite3.Connection, turn_id: str, student_id: str) -> sqlite3.Row:
    row = conn.execute(
        "SELECT turn_id FROM turns WHERE turn_id = ? AND student_id = ?",
        (turn_id, student_id),
    ).fetchone()
    if row is None:
        raise PathError(PathErrorCode.TURN_NOT_FOUND, f"turn {turn_id} not found")
    return row


def _class_turn(conn: sqlite3.Connection, turn_id: str, teacher_id: str) -> sqlite3.Row:
    row = conn.execute(
        "SELECT t.turn_id, t.student_id FROM turns t "
        "JOIN accounts a ON a.user_id = t.student_id "
        "JOIN classes c ON c.class_id = a.class_id "
        "WHERE t.turn_id = ? AND c.teacher_id = ?",
        (turn_id, teacher_id),
    ).fetchone()
    if row is None:
        raise PathError(PathErrorCode.TURN_NOT_FOUND, f"turn {turn_id} not found")
    return row


def _owned_adjustment(
    conn: sqlite3.Connection, adjustment_id: str, teacher_id: str
) -> PathAdjustmentRow:
    row = store.get_adjustment(conn, adjustment_id) if _exists(conn, adjustment_id) else None
    if row is None:
        raise PathError(
            PathErrorCode.ADJUSTMENT_NOT_FOUND, f"adjustment {adjustment_id} not found"
        )
    _class_turn(conn, row.turn_id, teacher_id)
    return row


def _exists(conn: sqlite3.Connection, adjustment_id: str) -> bool:
    row = conn.execute(
        "SELECT 1 FROM path_adjustments WHERE adjustment_id = ?", (adjustment_id,)
    ).fetchone()
    return row is not None


def propose(conn: sqlite3.Connection, *, turn_id: str, teacher_id: str) -> PathAdjustmentRow:
    """教师发起一次调整建议；不落事件，批准时才写 PATH_ADJUSTED。"""
    try:
        turn = _class_turn(conn, turn_id, teacher_id)
        summary = progress_service.summarize(conn, turn_id)
        actions = _attach_submission_pins(
            conn, turn_id, planner.decide_actions(summary)
        )
        if not actions:
            raise PathError(PathErrorCode.EMPTY_PATH, "no nodes to adjust")
        snapshot = {node.node_ref: node.level.value for node in summary.nodes}
        preferences = get_preferences(conn, str(turn["student_id"]))
        preference_snapshot = {
            "explanation_style": preferences.explanation_style,
            "session_minutes": preferences.session_minutes,
        }
        return store.insert_adjustment(
            conn,
            adjustment_id=f"adj-{uuid.uuid4().hex[:16]}",
            turn_id=turn_id,
            version=store.next_version(conn, turn_id),
            actions=actions,
            summary_snapshot=snapshot,
            preference_snapshot=preference_snapshot,
            created_by=teacher_id,
            created_at=_utc_now(),
        )
    except PathError:
        raise
    except sqlite3.Error as exc:
        raise PathError(PathErrorCode.STORAGE_UNAVAILABLE, "path adjustment unavailable") from exc


def _attach_submission_pins(
    conn: sqlite3.Connection,
    turn_id: str,
    actions: tuple[PathActionItem, ...],
) -> tuple[PathActionItem, ...]:
    rows = conn.execute(
        "SELECT submission_id, node_ref FROM submissions "
        "WHERE turn_id = ? AND node_ref IS NOT NULL "
        "ORDER BY created_at DESC, submission_id DESC",
        (turn_id,),
    ).fetchall()
    latest_by_node: dict[str, str] = {}
    for row in rows:
        latest_by_node.setdefault(str(row["node_ref"]), str(row["submission_id"]))
    return tuple(
        replace(
            action,
            reason=(
                f"{action.reason}; submission pin {latest_by_node[action.node_ref]}"
                if action.node_ref in latest_by_node
                else action.reason
            ),
        )
        for action in actions
    )


def decide(
    conn: sqlite3.Connection,
    *,
    adjustment_id: str,
    teacher_id: str,
    approve: bool,
    note: str | None = None,
) -> PathAdjustmentRow:
    """批准/驳回。批准写 `PATH_ADJUSTED` 事件（只记引用与计数，明细在表里）。"""
    try:
        row = _owned_adjustment(conn, adjustment_id, teacher_id)
        if row.state != PathAdjustmentState.PROPOSED.value:
            raise PathError(
                PathErrorCode.ADJUSTMENT_NOT_PROPOSED,
                f"adjustment {adjustment_id} already {row.state}",
            )
        if approve:
            current = plan_version_service.get_current_plan(conn, row.turn_id)
            raw_plan = current.get("plan")
            if not current.get("available") or not isinstance(raw_plan, dict):
                raise PathError(
                    PathErrorCode.EMPTY_PATH,
                    "a complete plan is required before applying path adjustments",
                )
            try:
                base_plan = Plan.model_validate(raw_plan)
                adjusted_plan = build_personalized_plan(base_plan, row.actions)
            except (ValueError, TypeError) as exc:
                raise PathError(
                    PathErrorCode.EMPTY_PATH,
                    "the suggested path cannot produce a valid plan",
                ) from exc
            try:
                plan_version_service.create_version(
                    conn,
                    turn_id=row.turn_id,
                    mode="direct",
                    plan=adjusted_plan.model_dump(),
                    reason=(note or "教师确认个性化路径建议"),
                    actor=teacher_id,
                )
            except PlanVersionError as exc:
                raise PathError(
                    PathErrorCode.EMPTY_PATH,
                    exc.message,
                    status_code=exc.http_status,
                ) from exc
        decided = store.mark_decided(
            conn,
            adjustment_id=adjustment_id,
            state=(
                PathAdjustmentState.APPROVED.value
                if approve
                else PathAdjustmentState.REJECTED.value
            ),
            decided_by=teacher_id,
            decided_at=_utc_now(),
            note=note,
        )
        if approve:
            append_event_in_txn(
                conn,
                decided.turn_id,
                TurnEvent.PATH_ADJUSTED,
                {
                    "adjustment_id": decided.adjustment_id,
                    "version": decided.version,
                    "node_count": len(decided.actions),
                },
            )
        return decided
    except PathError:
        raise
    except sqlite3.Error as exc:
        raise PathError(PathErrorCode.STORAGE_UNAVAILABLE, "path adjustment unavailable") from exc


def list_for_turn(
    conn: sqlite3.Connection, *, turn_id: str, actor_id: str, is_student: bool
) -> list[PathAdjustmentRow]:
    try:
        if is_student:
            _owned_turn(conn, turn_id, actor_id)
        else:
            _class_turn(conn, turn_id, actor_id)
        rows = store.list_for_turn(conn, turn_id)
        if is_student:
            return [row for row in rows if row.state == PathAdjustmentState.APPROVED.value]
        return rows
    except PathError:
        raise
    except sqlite3.Error as exc:
        raise PathError(PathErrorCode.STORAGE_UNAVAILABLE, "path adjustment unavailable") from exc


def rules_available() -> rules_module.PathRules:
    return rules_module.load_rules()


def compare_versions(
    conn: sqlite3.Connection,
    *,
    turn_id: str,
    actor_id: str,
    is_student: bool,
    from_version: int | None = None,
    to_version: int | None = None,
) -> diff.PathDiff:
    """默认对比"最新两版"；显式给版本号时按给定版本比。

    只读：不写事件、不改状态——差异本身不是一个具体动作，只是两版判断之间的解释。
    """
    try:
        if is_student:
            _owned_turn(conn, turn_id, actor_id)
        else:
            _class_turn(conn, turn_id, actor_id)

        rows = store.list_for_turn(conn, turn_id)
        if len(rows) < 2 and (from_version is None or to_version is None):
            raise PathError(
                PathErrorCode.ADJUSTMENT_NOT_FOUND, "need at least two versions to compare"
            )
        by_version = {row.version: row for row in rows}

        if to_version is None:
            to_row = rows[0]
            to_version = to_row.version
        else:
            to_row = by_version.get(to_version)
            if to_row is None:
                raise PathError(
                    PathErrorCode.ADJUSTMENT_NOT_FOUND,
                    f"version {to_version} not found",
                )

        if from_version is None:
            older = [row for row in rows if row.version < to_version]
            if not older:
                raise PathError(
                    PathErrorCode.ADJUSTMENT_NOT_FOUND,
                    "no earlier version to compare",
                )
            from_row = older[0]
            from_version = from_row.version
        else:
            from_row = by_version.get(from_version)
            if from_row is None:
                raise PathError(
                    PathErrorCode.ADJUSTMENT_NOT_FOUND,
                    f"version {from_version} not found",
                )

        actions_diff = diff.diff_actions(
            from_row.actions,
            to_row.actions,
            from_version=from_version,
            to_version=to_version,
        )
        return diff.PathDiff(
            from_version=actions_diff.from_version,
            to_version=actions_diff.to_version,
            changes=actions_diff.changes,
            level_changes=diff.diff_levels(
                from_row.summary_snapshot, to_row.summary_snapshot
            ),
        )
    except PathError:
        raise
    except sqlite3.Error as exc:
        raise PathError(PathErrorCode.STORAGE_UNAVAILABLE, "path adjustment unavailable") from exc
