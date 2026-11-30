"""证据熔断器（T23）：按班级（scope_id）记账，三态 CLOSED / OPEN / HALF_OPEN。

两个开闸条件：
1. 硬条件：抓到伪造引用（`hard_forgery=True`）——一次即 OPEN，这是验收口径里的
   "伪造 ref 100% 熔断"，不能靠比例稀释；
2. 比例条件：窗口内失败率 ≥ 50% 且样本 ≥ 2。

OPEN 冷却 `EVAL_BREAKER_COOLDOWN_SECONDS`（默认 60s）后进入 HALF_OPEN，
放一次试探：成功即 CLOSED，失败立刻回到 OPEN。
"""

from __future__ import annotations

import os
import sqlite3
from datetime import datetime, timedelta, timezone

from evaluations.enums import BreakerState
from evaluations.models import BreakerRow

FAILURE_RATE_THRESHOLD = 0.5
MIN_SAMPLES = 2
SCOPE_ENV = "EVAL_BREAKER_SCOPE"
_VALID_SCOPES = ("class", "teacher", "class_teacher")


def scope_for(class_id: str, teacher_id: str) -> str:
    """熔断记账的作用域；默认按班级，可用环境变量细化到教师。

    - class（默认）：一个班一次事故，全班降级——最保守，也最容易被误解成"某老师连坐"；
    - teacher：按教师隔离，适合教研组共用同一批班级；
    - class_teacher：班级 × 教师，多租户下最细。
    """
    raw = os.environ.get(SCOPE_ENV, "class").strip().lower()
    mode = raw if raw in _VALID_SCOPES else "class"
    if mode == "teacher":
        return f"teacher:{teacher_id}"
    if mode == "class_teacher":
        return f"class:{class_id}|teacher:{teacher_id}"
    return class_id


def _cooldown_seconds() -> int:
    raw = os.environ.get("EVAL_BREAKER_COOLDOWN_SECONDS", "60")
    try:
        value = int(raw)
    except (TypeError, ValueError):
        return 60
    return max(0, value)


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(moment: datetime) -> str:
    return moment.isoformat()


def _to_row(row: sqlite3.Row) -> BreakerRow:
    return BreakerRow(
        scope_id=str(row["scope_id"]),
        state=BreakerState(str(row["state"])),
        failure_count=int(row["failure_count"]),
        success_count=int(row["success_count"]),
        opened_at=None if row["opened_at"] is None else str(row["opened_at"]),
        updated_at=str(row["updated_at"]),
    )


def _read(conn: sqlite3.Connection, scope_id: str) -> BreakerRow | None:
    row = conn.execute(
        "SELECT scope_id, state, failure_count, success_count, opened_at, "
        "updated_at FROM evaluation_breakers WHERE scope_id = ?",
        (scope_id,),
    ).fetchone()
    return None if row is None else _to_row(row)


def _write(conn: sqlite3.Connection, row: BreakerRow) -> BreakerRow:
    conn.execute(
        "INSERT INTO evaluation_breakers "
        "(scope_id, state, failure_count, success_count, opened_at, updated_at) "
        "VALUES (?, ?, ?, ?, ?, ?) "
        "ON CONFLICT(scope_id) DO UPDATE SET "
        "state = excluded.state, "
        "failure_count = excluded.failure_count, "
        "success_count = excluded.success_count, "
        "opened_at = excluded.opened_at, "
        "updated_at = excluded.updated_at",
        (
            row.scope_id,
            str(row.state),
            row.failure_count,
            row.success_count,
            row.opened_at,
            row.updated_at,
        ),
    )
    return row


def _default(scope_id: str) -> BreakerRow:
    now = _iso(_now())
    return BreakerRow(
        scope_id=scope_id,
        state=BreakerState.CLOSED,
        failure_count=0,
        success_count=0,
        opened_at=None,
        updated_at=now,
    )


def _cooldown_elapsed(row: BreakerRow, now: datetime) -> bool:
    if row.opened_at is None:
        return False
    try:
        opened = datetime.fromisoformat(row.opened_at)
    except ValueError:
        return True
    return now - opened >= timedelta(seconds=_cooldown_seconds())


def refresh(conn: sqlite3.Connection, scope_id: str) -> BreakerRow:
    """读当前状态，并把"冷却已过"的 OPEN 推进到 HALF_OPEN（会落库）。"""
    row = _read(conn, scope_id)
    if row is None:
        return _default(scope_id)
    if row.state is BreakerState.OPEN and _cooldown_elapsed(row, _now()):
        row = BreakerRow(
            scope_id=row.scope_id,
            state=BreakerState.HALF_OPEN,
            failure_count=row.failure_count,
            success_count=row.success_count,
            opened_at=row.opened_at,
            updated_at=_iso(_now()),
        )
        return _write(conn, row)
    return row


def is_blocked(conn: sqlite3.Connection, scope_id: str) -> bool:
    return refresh(conn, scope_id).state is BreakerState.OPEN


def record_success(conn: sqlite3.Connection, scope_id: str) -> BreakerRow:
    row = refresh(conn, scope_id)
    if row.state in (BreakerState.OPEN, BreakerState.HALF_OPEN):
        # 试探成功：清零重来，避免一次事故把整学期钉死在 OPEN。
        return _write(
            conn,
            BreakerRow(
                scope_id=scope_id,
                state=BreakerState.CLOSED,
                failure_count=0,
                success_count=0,
                opened_at=None,
                updated_at=_iso(_now()),
            ),
        )
    return _write(
        conn,
        BreakerRow(
            scope_id=scope_id,
            state=row.state,
            failure_count=row.failure_count,
            success_count=row.success_count + 1,
            opened_at=row.opened_at,
            updated_at=_iso(_now()),
        ),
    )


def record_failure(
    conn: sqlite3.Connection,
    scope_id: str,
    *,
    hard_forgery: bool = False,
    weight: int = 1,
) -> BreakerRow:
    """记一次失败。

    `weight` 是逐引用记账（S4）：一份草稿里伪造了 3 枚编号，就是 3 次证据失败，
    而不是 1 次——否则"假一点"永远够不到比例阈值，统计口径会替伪造者稀释事故。
    """
    row = refresh(conn, scope_id)
    failures = row.failure_count + max(1, weight)
    successes = row.success_count
    samples = failures + successes
    rate = failures / samples if samples else 0.0
    trip = hard_forgery or (
        samples >= MIN_SAMPLES and rate >= FAILURE_RATE_THRESHOLD
    )
    if trip:
        return _write(
            conn,
            BreakerRow(
                scope_id=scope_id,
                state=BreakerState.OPEN,
                failure_count=failures,
                success_count=successes,
                opened_at=_iso(_now()),
                updated_at=_iso(_now()),
            ),
        )
    return _write(
        conn,
        BreakerRow(
            scope_id=scope_id,
            state=row.state,
            failure_count=failures,
            success_count=successes,
            opened_at=row.opened_at,
            updated_at=_iso(_now()),
        ),
    )
