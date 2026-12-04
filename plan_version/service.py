from __future__ import annotations

import sqlite3
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from dataclasses import asdict
from datetime import datetime, timezone

from plan_version import content, store
from plan_version.apply import maybe_apply_pending
from plan_version.enums import ContentState, PlanVersionSource, PlanVersionStatus
from plan_version.errors import PlanVersionError, PlanVersionErrorCode, TurnAbsentError
from plan_version.models import PlanVersionRecord, PlanVersionView

TERMINAL_STATUSES = frozenset({"DONE", "FAILED"})
MAX_REASON = 500
_MODES = frozenset({"suggest", "direct"})


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


@contextmanager
def _write_txn(conn: sqlite3.Connection) -> Iterator[None]:
    owns = not conn.in_transaction
    if owns:
        conn.execute("BEGIN IMMEDIATE")
    try:
        yield
        if owns:
            conn.execute("COMMIT")
    except BaseException:
        if owns and conn.in_transaction:
            conn.execute("ROLLBACK")
        raise


def load_scoped_turn(
    conn: sqlite3.Connection,
    turn_id: str,
    scope_sql: str | None = None,
    scope_params: Sequence[object] = (),
) -> sqlite3.Row | None:
    sql = (
        "SELECT t.turn_id, t.student_id, t.topic, t.status, t.seq, "
        "t.plan_version, t.require_plan_approval "
        "FROM turns t WHERE t.turn_id = ?"
    )
    params: list[object] = [turn_id]
    if scope_sql:
        sql += f" AND {scope_sql}"
        params.extend(scope_params)
    return conn.execute(sql, tuple(params)).fetchone()


def _require_turn(
    conn: sqlite3.Connection,
    turn_id: str,
    scope_sql: str | None,
    scope_params: Sequence[object],
) -> sqlite3.Row:
    row = load_scoped_turn(conn, turn_id, scope_sql, scope_params)
    if row is None:
        raise TurnAbsentError(turn_id)
    return row


def _normalize_reason(reason: object, *, required: bool) -> str | None:
    if reason is None or not isinstance(reason, str):
        if required:
            raise PlanVersionError(PlanVersionErrorCode.PLAN_REASON_REQUIRED)
        return None
    stripped = reason.strip()
    if not stripped:
        if required:
            raise PlanVersionError(PlanVersionErrorCode.PLAN_REASON_REQUIRED)
        return None
    if len(stripped) > MAX_REASON:
        raise PlanVersionError(PlanVersionErrorCode.PLAN_REASON_REQUIRED)
    return stripped


def _view(record: PlanVersionRecord) -> PlanVersionView:
    plan, _state = content.decode(record.plan_content)
    complete = record.content_state is ContentState.COMPLETE and plan is not None
    node_count = 0 if not complete or plan is None else len(plan.nodes)
    dependency_count = 0 if not complete or plan is None else len(plan.dependencies)
    return PlanVersionView(
        version=record.version,
        status=str(record.status),
        source=str(record.source),
        content_state=str(record.content_state),
        node_count=node_count,
        dependency_count=dependency_count,
        applied_at=record.applied_at,
        reason=record.reason,
        created_by=record.created_by,
        created_at=record.created_at,
        superseded_by=record.superseded_by,
        rebased_from=record.rebased_from,
    )


def create_version(
    conn: sqlite3.Connection,
    *,
    turn_id: str,
    mode: str,
    plan: object,
    reason: object,
    actor: str,
    scope_sql: str | None = None,
    scope_params: Sequence[object] = (),
) -> PlanVersionView:
    row = _require_turn(conn, turn_id, scope_sql, scope_params)
    if str(row["status"]) in TERMINAL_STATUSES:
        raise PlanVersionError(PlanVersionErrorCode.PLAN_TURN_TERMINAL)
    if mode not in _MODES:
        raise PlanVersionError(PlanVersionErrorCode.PLAN_CHANGE_INVALID)

    normalized_reason = _normalize_reason(reason, required=mode == "direct")
    whitelist, _source = content.derive_whitelist(conn, turn_id, plan)
    validated = content.validate(plan, whitelist)
    payload = content.encode(validated)
    source = (
        PlanVersionSource.SUGGEST if mode == "suggest" else PlanVersionSource.DIRECT
    )

    try:
        with _write_txn(conn):
            # 合法的待生效版本最多一个（COMPLETE）。学生驳回留下的是
            # metadata-only 版本，它不携带可执行内容，必须允许教师在其上
            # 继续代改；否则“驳回 → 教师改 → 放行”这条主链会被误判冲突。
            pending_complete = conn.execute(
                "SELECT COUNT(*) FROM plan_versions "
                "WHERE turn_id = ? AND status = 'pending' "
                "AND content_state = 'complete'",
                (turn_id,),
            ).fetchone()[0]
            if int(pending_complete):
                raise PlanVersionError(PlanVersionErrorCode.PLAN_CHANGE_INVALID)
            version = store.next_version(conn, turn_id)
            store.mark_superseded(conn, turn_id, version)
            record = store.insert_version(
                conn,
                turn_id=turn_id,
                version=version,
                status=PlanVersionStatus.PENDING,
                source=source,
                plan_content=payload,
                content_state=ContentState.COMPLETE,
                reason=normalized_reason,
                created_by=actor,
                created_at=_utc_now(),
            )
            # F-A：回合还停在 READY、一步都没开始时，版本创建即生效并
            # 重建执行图；已开始（RUNNING 或任一 step 非 PENDING）的回合
            # 仍走“边界生效”，不打断学生。
            if str(row["status"]) == "READY" and store.can_rebuild_steps(
                conn, turn_id
            ):
                maybe_apply_pending(conn, turn_id)
                refreshed = store.get_version(conn, turn_id, version)
                if refreshed is not None:
                    record = refreshed
    except sqlite3.IntegrityError as exc:
        raise PlanVersionError(PlanVersionErrorCode.PLAN_CHANGE_INVALID) from exc
    return _view(record)


def rollback(
    conn: sqlite3.Connection,
    *,
    turn_id: str,
    target_version: int,
    reason: object,
    actor: str,
    scope_sql: str | None = None,
    scope_params: Sequence[object] = (),
) -> PlanVersionView:
    row = _require_turn(conn, turn_id, scope_sql, scope_params)
    if str(row["status"]) in TERMINAL_STATUSES:
        raise PlanVersionError(PlanVersionErrorCode.PLAN_TURN_TERMINAL)

    normalized_reason = _normalize_reason(reason, required=True)
    target = store.get_version(conn, turn_id, target_version)
    if target is None:
        raise PlanVersionError(PlanVersionErrorCode.PLAN_VERSION_NOT_FOUND)
    if target.status is not PlanVersionStatus.APPLIED:
        raise PlanVersionError(
            PlanVersionErrorCode.PLAN_ROLLBACK_TARGET_INVALID
        )

    try:
        with _write_txn(conn):
            # 合法的待生效版本最多一个（COMPLETE）。学生驳回留下的是
            # metadata-only 版本，它不携带可执行内容，必须允许教师在其上
            # 继续代改；否则“驳回 → 教师改 → 放行”这条主链会被误判冲突。
            pending_complete = conn.execute(
                "SELECT COUNT(*) FROM plan_versions "
                "WHERE turn_id = ? AND status = 'pending' "
                "AND content_state = 'complete'",
                (turn_id,),
            ).fetchone()[0]
            if int(pending_complete):
                raise PlanVersionError(PlanVersionErrorCode.PLAN_CHANGE_INVALID)
            version = store.next_version(conn, turn_id)
            store.mark_superseded(conn, turn_id, version)
            record = store.insert_version(
                conn,
                turn_id=turn_id,
                version=version,
                status=PlanVersionStatus.PENDING,
                source=PlanVersionSource.ROLLBACK,
                plan_content=target.plan_content,
                content_state=target.content_state,
                reason=normalized_reason,
                created_by=actor,
                created_at=_utc_now(),
                rebased_from=target.version,
            )
            if str(row["status"]) == "READY" and store.can_rebuild_steps(
                conn, turn_id
            ):
                maybe_apply_pending(conn, turn_id)
                refreshed = store.get_version(conn, turn_id, version)
                if refreshed is not None:
                    record = refreshed
    except sqlite3.IntegrityError as exc:
        raise PlanVersionError(PlanVersionErrorCode.PLAN_CHANGE_INVALID) from exc
    return _view(record)


def list_versions(conn: sqlite3.Connection, turn_id: str) -> dict[str, object]:
    row = store.get_turn(conn, turn_id)
    if row is None:
        raise TurnAbsentError(turn_id)
    pointer = row["plan_version"]
    return {
        "turn_id": turn_id,
        "current_plan_version": None if pointer is None else int(pointer),
        "turn_status": str(row["status"]),
        "versions": [asdict(_view(item)) for item in store.list_versions(conn, turn_id)],
    }


def get_current_plan(
    conn: sqlite3.Connection,
    turn_id: str,
    requested_version: int | None = None,
) -> dict[str, object]:
    row = store.get_turn(conn, turn_id)
    if row is None:
        raise TurnAbsentError(turn_id)
    pointer = None if row["plan_version"] is None else int(row["plan_version"])

    if requested_version is not None and requested_version != pointer:
        raise PlanVersionError(
            PlanVersionErrorCode.PLAN_VERSION_CONFLICT,
            current_plan_version=pointer,
        )

    if pointer is None or pointer <= 0:
        return {
            "turn_id": turn_id,
            "plan_version": None,
            "content_state": str(ContentState.METADATA_ONLY),
            "available": False,
            "plan": {"plan_id": None, "nodes": [], "dependencies": []},
            "applied_at": None,
        }

    record = store.get_version(conn, turn_id, pointer)
    if record is None:
        raise PlanVersionError(
            PlanVersionErrorCode.PLAN_VERSION_NOT_FOUND,
            current_plan_version=pointer,
        )
    plan, state = content.decode(record.plan_content)
    available = record.content_state is ContentState.COMPLETE and (
        state is ContentState.COMPLETE and plan is not None
    )
    return {
        "turn_id": turn_id,
        "plan_version": pointer,
        "content_state": str(record.content_state),
        "available": available,
        "plan": (
            plan.model_dump()
            if plan is not None
            else {"plan_id": None, "nodes": [], "dependencies": []}
        ),
        "source": str(record.source),
        "applied_at": record.applied_at,
    }


def compare(
    conn: sqlite3.Connection,
    turn_id: str,
    from_version: int,
    to_version: int,
) -> dict[str, object]:
    if store.get_turn(conn, turn_id) is None:
        raise TurnAbsentError(turn_id)
    from_record = store.get_version(conn, turn_id, from_version)
    to_record = store.get_version(conn, turn_id, to_version)
    if from_record is None or to_record is None:
        raise PlanVersionError(PlanVersionErrorCode.PLAN_VERSION_NOT_FOUND)
    result = asdict(content.diff(from_record, to_record))
    result["turn_id"] = turn_id
    result["from_content_state"] = str(from_record.content_state)
    result["to_content_state"] = str(to_record.content_state)
    return result


def list_teacher_turns(
    conn: sqlite3.Connection,
    *,
    scope_sql: str,
    scope_params: Sequence[object],
    student_id: str | None = None,
    limit: int = 20,
) -> list[dict[str, object]]:
    sql = (
        "SELECT t.turn_id, t.student_id, t.topic, t.status, t.plan_version, "
        "t.updated_at, a.display_name AS student_name "
        "FROM turns t JOIN accounts a ON a.user_id = t.student_id "
        "WHERE a.role = 'student'"
    )
    params: list[object] = []
    if scope_sql:
        sql += f" AND {scope_sql}"
        params.extend(scope_params)
    if student_id:
        sql += " AND t.student_id = ?"
        params.append(student_id)
    sql += " ORDER BY t.updated_at DESC, t.turn_id ASC LIMIT ?"
    params.append(int(limit))

    rows = conn.execute(sql, tuple(params)).fetchall()
    return [
        {
            "turn_id": str(row["turn_id"]),
            "student_id": str(row["student_id"]),
            "student_name": str(row["student_name"]),
            "topic": str(row["topic"]),
            "status": str(row["status"]),
            "plan_version": (
                None if row["plan_version"] is None else int(row["plan_version"])
            ),
            "updated_at": str(row["updated_at"]),
        }
        for row in rows
    ]