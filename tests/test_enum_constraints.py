"""tech_debt #11：枚举列的 CHECK 约束检测。

这些用例之前一直缺（写 schema 时 pytest 跑不起来），现在补上：
- 新库必须三张表都带 CHECK；
- 非法值必须真的被 SQLite 拒；
- 历史库（ALTER TABLE 加不上 CHECK）必须能被检出来，且只告警一次。
"""

from __future__ import annotations

import logging
import sqlite3
from pathlib import Path

import pytest

from api import db as api_db
from api.db import ENUM_CHECKS, missing_enum_checks
from models import TurnStatus
from scheduler.enums import StepStatus, TurnEvent

SCHEMA_SQL = Path(__file__).resolve().parent.parent / "api" / "schema.sql"

TURN_INSERT = (
    "INSERT INTO turns (turn_id, student_id, topic, status, seq, "
    "created_at, updated_at) VALUES (?, 's1', 'x', ?, 0, "
    "'2026-01-01', '2026-01-01')"
)
STEP_INSERT = (
    "INSERT INTO steps (step_id, turn_id, node_ref, status, order_no, "
    "created_at) VALUES (?, 't1', NULL, ?, ?, '2026-01-01')"
)
EVENT_INSERT = (
    "INSERT INTO events (event_id, turn_id, type, payload, seq, created_at) "
    "VALUES (?, 't1', ?, '{}', ?, '2026-01-01')"
)


def _memory_conn() -> sqlite3.Connection:
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    return conn


@pytest.fixture()
def fresh_db(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("DB_PATH", str(tmp_path / "enum.db"))
    assert api_db.init_db() is True
    conn = api_db.get_connection()
    try:
        conn.execute(TURN_INSERT, ("t1", TurnStatus.DRAFT.value))
        yield conn
    finally:
        conn.close()


def test_fresh_schema_has_every_enum_check(fresh_db: sqlite3.Connection) -> None:
    assert missing_enum_checks(fresh_db) == []
    assert set(ENUM_CHECKS) == {"turns", "steps", "events"}


def test_fresh_schema_records_current_version(fresh_db: sqlite3.Connection) -> None:
    row = fresh_db.execute(
        "SELECT value FROM schema_meta WHERE key = 'enum_checks'"
    ).fetchone()
    assert row is not None
    assert row["value"] == api_db._ENUM_CHECKS_VERSION


@pytest.mark.parametrize(
    ("column", "sql", "value"),
    [
        ("status", TURN_INSERT, "BOGUS"),
        (
            "status",
            STEP_INSERT,
            "WEIRD",
        ),
        (
            "type",
            EVENT_INSERT,
            "NOPE",
        ),
    ],
)
def test_illegal_enum_value_is_rejected(
    fresh_db: sqlite3.Connection, column: str, sql: str, value: str
) -> None:
    args: tuple[object, ...]
    if sql is TURN_INSERT:
        args = ("bad-turn", value)
    elif sql is STEP_INSERT:
        args = ("bad-step", value, 99)
    else:
        args = ("bad-event", value, 99)

    with pytest.raises(sqlite3.IntegrityError) as excinfo:
        fresh_db.execute(sql, args)

    message = str(excinfo.value)
    assert "CHECK constraint failed" in message
    assert column in message


@pytest.mark.parametrize("status", [status.value for status in TurnStatus])
def test_every_legal_turn_status_is_accepted(
    fresh_db: sqlite3.Connection, status: str
) -> None:
    fresh_db.execute(TURN_INSERT, (f"turn-{status}", status))


def test_every_event_type_is_accepted(fresh_db: sqlite3.Connection) -> None:
    for index, event in enumerate(TurnEvent, start=1):
        fresh_db.execute(EVENT_INSERT, (f"ev-{index}", event.value, index))


def test_every_step_status_is_accepted(fresh_db: sqlite3.Connection) -> None:
    for index, status in enumerate(StepStatus, start=1):
        fresh_db.execute(STEP_INSERT, (f"step-{index}", status.value, index))


def _legacy_conn() -> sqlite3.Connection:
    """模拟历史库：steps 是 ALTER 时代建的表，没有 CHECK。"""
    conn = _memory_conn()
    conn.executescript(
        """
        CREATE TABLE schema_meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
        CREATE TABLE turns (
            turn_id TEXT PRIMARY KEY,
            status TEXT NOT NULL
                CHECK (status IN ('DRAFT', 'READY', 'RUNNING',
                                  'PENDING_GATE', 'DONE', 'FAILED'))
        );
        CREATE TABLE events (
            event_id TEXT PRIMARY KEY,
            type TEXT NOT NULL
                CHECK (type IN ('TURN_CREATED', 'PLAN_VALIDATED',
                                'STEP_STARTED', 'STEP_COMPLETED',
                                'GATE_RESOLVED', 'TURN_FAILED'))
        );
        CREATE TABLE steps (step_id TEXT PRIMARY KEY, status TEXT NOT NULL);
        """
    )
    return conn


def test_legacy_table_without_check_is_detected(
    caplog: pytest.LogCaptureFixture,
) -> None:
    conn = _legacy_conn()
    try:
        # steps 没有 CHECK，events 的 CHECK 还停在 6 值，两张表都过期。
        assert missing_enum_checks(conn) == ["steps", "events"]

        with caplog.at_level(logging.WARNING, logger="api.db"):
            api_db._record_enum_checks(conn)

        warnings = [r for r in caplog.records if r.levelno == logging.WARNING]
        assert len(warnings) == 1
        assert "steps" in warnings[0].getMessage()

        row = conn.execute(
            "SELECT value FROM schema_meta WHERE key = 'enum_checks'"
        ).fetchone()
        assert row["value"] == "pending"
    finally:
        conn.close()


def test_pending_state_warns_only_once_on_restart(
    caplog: pytest.LogCaptureFixture,
) -> None:
    conn = _legacy_conn()
    try:
        with caplog.at_level(logging.WARNING, logger="api.db"):
            api_db._record_enum_checks(conn)
            api_db._record_enum_checks(conn)

        warnings = [r for r in caplog.records if r.levelno == logging.WARNING]
        assert len(warnings) == 1
    finally:
        conn.close()


def _sql_enum_values(enum: object) -> str:
    """把枚举值渲染成 CHECK (...) 里的字面量列表。"""
    return ", ".join(f"'{member.value}'" for member in enum)  # type: ignore[attr-defined]


def test_legacy_library_is_upgraded_after_rebuild(
    caplog: pytest.LogCaptureFixture,
) -> None:
    conn = _legacy_conn()
    try:
        api_db._record_enum_checks(conn)  # pending
        conn.execute("DROP TABLE steps")
        conn.execute(
            "CREATE TABLE steps (step_id TEXT PRIMARY KEY, status TEXT NOT NULL "
            f"CHECK (status IN ({_sql_enum_values(StepStatus)})))"
        )
        conn.execute("DROP TABLE events")
        conn.execute(
            "CREATE TABLE events (event_id TEXT PRIMARY KEY, type TEXT NOT NULL "
            f"CHECK (type IN ({_sql_enum_values(TurnEvent)})))"
        )

        with caplog.at_level(logging.INFO, logger="api.db"):
            api_db._record_enum_checks(conn)

        assert missing_enum_checks(conn) == []
        row = conn.execute(
            "SELECT value FROM schema_meta WHERE key = 'enum_checks'"
        ).fetchone()
        assert row["value"] == api_db._ENUM_CHECKS_VERSION
        assert any("verified" in r.getMessage() for r in caplog.records)
    finally:
        conn.close()
