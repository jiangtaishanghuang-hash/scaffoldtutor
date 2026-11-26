"""卡 4（T22 前置）：STEP_FAILED 事件契约四处同步。

S-01~S-05：写入推进与载荷往返、越界校验、回放兼容、CHECK 封闭、旧库自愈。
S-06（契约枚举）由 tests/test_api_contract.py 承接，不属于本文件。
"""

from __future__ import annotations

import json
import re
import sqlite3
from collections.abc import Iterator
from pathlib import Path

import pytest

from api import db as api_db
from models import TurnStatus
from scheduler.enums import NON_TRANSITION_EVENTS, SchedulerErrorCode, TurnEvent
from scheduler.errors import SchedulerError
from scheduler.events import append_event_in_txn
from scheduler.resume import StoredEvent, replay_events

SCHEMA_SQL = Path(__file__).resolve().parents[1] / "api" / "schema.sql"

TURN_INSERT = (
    "INSERT INTO turns (turn_id, student_id, topic, status, seq, "
    "created_at, updated_at) VALUES (?, 's1', 'topic', ?, 0, "
    "'2026-01-01T00:00:00+00:00', '2026-01-01T00:00:00+00:00')"
)

VALID_STEP_FAILED = {
    "node_ref": "E-1",
    "reason_code": "judge_failed",
    "failed_seq": 2,
}


@pytest.fixture()
def conn(tmp_path, monkeypatch) -> Iterator[sqlite3.Connection]:
    monkeypatch.setenv("DB_PATH", str(tmp_path / "events.db"))
    assert api_db.init_db() is True
    connection = api_db.get_connection()
    connection.execute(TURN_INSERT, ("t1", "RUNNING"))
    yield connection
    connection.close()


def _turn_seq(conn: sqlite3.Connection, turn_id: str = "t1") -> int:
    row = conn.execute(
        "SELECT seq FROM turns WHERE turn_id = ?", (turn_id,)
    ).fetchone()
    assert row is not None
    return int(row["seq"])


def test_S_01_step_failed_write_advances_seq_and_roundtrips(
    conn: sqlite3.Connection,
) -> None:
    seq = append_event_in_txn(conn, "t1", TurnEvent.STEP_FAILED, VALID_STEP_FAILED)

    assert seq == 1
    assert _turn_seq(conn) == 1
    row = conn.execute(
        "SELECT type, seq, payload FROM events WHERE turn_id = 't1'"
    ).fetchone()
    assert row["type"] == "STEP_FAILED"
    assert int(row["seq"]) == 1
    payload = json.loads(row["payload"])
    assert payload["node_ref"] == "E-1"
    assert payload["reason_code"] == "judge_failed"
    assert payload["failed_seq"] == 2


def test_S_02_invalid_step_failed_payloads_do_not_consume_seq(
    conn: sqlite3.Connection,
) -> None:
    cases: list[dict[str, object]] = [
        {"node_ref": "   ", "reason_code": "judge_failed", "failed_seq": 1},
        {"node_ref": "E-1", "reason_code": "judge_failed", "failed_seq": 0},
        {"node_ref": "E-1", "reason_code": "free_text", "failed_seq": 1},
        {
            "node_ref": "E-1",
            "reason_code": "judge_failed",
            "failed_seq": 1,
            "extra": True,
        },
    ]
    for payload in cases:
        with pytest.raises(SchedulerError) as excinfo:
            append_event_in_txn(conn, "t1", TurnEvent.STEP_FAILED, payload)
        assert excinfo.value.code is SchedulerErrorCode.INVALID_TRANSITION
        assert _turn_seq(conn) == 0


def test_S_03_step_failed_replays_as_non_transition(conn: sqlite3.Connection) -> None:
    assert TurnEvent.STEP_FAILED in NON_TRANSITION_EVENTS

    events = [
        StoredEvent(seq=1, type=TurnEvent.TURN_CREATED, payload={"student_id": "s1", "topic": "t"}),
        StoredEvent(seq=2, type=TurnEvent.STEP_CREATED, payload={"order_no": 1, "node_ref": "E-1"}),
        StoredEvent(seq=3, type=TurnEvent.STEP_FAILED, payload=VALID_STEP_FAILED),
    ]
    result = replay_events(events)

    assert result.ok is True
    assert result.state is TurnStatus.DRAFT
    assert result.next_seq == 4


def test_S_04_unknown_event_type_is_rejected_by_check(
    conn: sqlite3.Connection,
) -> None:
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute(
            "INSERT INTO events (event_id, turn_id, type, payload, seq, created_at) "
            "VALUES ('e-unknown', 't1', 'UNKNOWN_EVENT', '{}', 1, "
            "'2026-01-01T00:00:00+00:00')"
        )
    conn.rollback()
    assert conn.execute("SELECT COUNT(*) AS n FROM events").fetchone()["n"] == 0


def _legacy_sql_without_step_failed() -> str:
    """当前 schema 但 events CHECK 少 STEP_FAILED（11 值）的旧库。"""
    sql = SCHEMA_SQL.read_text(encoding="utf-8")
    return re.sub(r"\n\s*'STEP_FAILED',", "", sql)


def _build_legacy_11(path: Path) -> None:
    conn = sqlite3.connect(str(path))
    try:
        conn.executescript(_legacy_sql_without_step_failed())
        conn.execute(
            "INSERT INTO turns (turn_id, student_id, topic, status, seq, "
            "created_at, updated_at) VALUES ('t1', 's1', 'topic', 'RUNNING', 0, "
            "'2026-01-01T00:00:00+00:00', '2026-01-01T00:00:00+00:00')"
        )
        conn.execute(
            "INSERT INTO events (event_id, turn_id, type, payload, seq, created_at) "
            "VALUES ('ev-1', 't1', 'HINT_SHOWN', '{\"level\": 1, \"order_no\": 1}', "
            "1, '2026-01-01T00:00:00+00:00')"
        )
        conn.commit()
    finally:
        conn.close()


def test_S_05_legacy_11_value_db_is_rebuilt_to_12_values(
    tmp_path: Path, monkeypatch
) -> None:
    db_path = tmp_path / "legacy.db"
    _build_legacy_11(db_path)
    monkeypatch.setenv("DB_PATH", str(db_path))

    assert api_db.init_db() is True
    conn = api_db.get_connection()
    try:
        events_sql = conn.execute(
            "SELECT sql FROM sqlite_master WHERE type = 'table' AND name = 'events'"
        ).fetchone()["sql"]
        assert "STEP_FAILED" in events_sql
        assert conn.execute("SELECT COUNT(*) AS n FROM events").fetchone()["n"] == 1
        assert conn.execute(
            "SELECT COUNT(*) AS n FROM sqlite_master "
            "WHERE type = 'table' AND name = 'events_legacy'"
        ).fetchone()["n"] == 0
    finally:
        conn.close()

    assert api_db.init_db() is True
    conn = api_db.get_connection()
    try:
        assert conn.execute("SELECT COUNT(*) AS n FROM events").fetchone()["n"] == 1
    finally:
        conn.close()