"""卡 2（T-10）：非迁移事件的统一写入点。

这四条事件（STEP_CREATED / GATE_CREATED / HINT_SHOWN / GATE_REJECTED）不改状态，
但必须占用事件序号并推进 turns.seq，否则重放会认为事件流有缺口。
"""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator

import pytest

from api import db as api_db
from scheduler.enums import NON_TRANSITION_EVENTS, SchedulerErrorCode, TurnEvent
from scheduler.errors import SchedulerError
from scheduler.events import append_event, append_event_in_txn

TURN_INSERT = (
    "INSERT INTO turns (turn_id, student_id, topic, status, seq, "
    "created_at, updated_at) VALUES (?, 's1', 'topic', ?, 0, "
    "'2026-01-01T00:00:00+00:00', '2026-01-01T00:00:00+00:00')"
)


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


def test_hint_event_advances_seq(conn: sqlite3.Connection) -> None:
    seq = append_event_in_txn(
        conn, "t1", TurnEvent.HINT_SHOWN, {"level": 1, "order_no": 1}
    )

    assert seq == 1
    assert _turn_seq(conn) == 1
    row = conn.execute(
        "SELECT type, seq, payload FROM events WHERE turn_id = 't1'"
    ).fetchone()
    assert row["type"] == "HINT_SHOWN"
    assert int(row["seq"]) == 1
    assert '"level": 1' in row["payload"]


def test_events_keep_increasing_seq(conn: sqlite3.Connection) -> None:
    assert append_event_in_txn(
        conn, "t1", TurnEvent.STEP_CREATED, {"order_no": 1, "node_ref": "E-1"}
    ) == 1
    assert append_event_in_txn(
        conn, "t1", TurnEvent.GATE_REJECTED, {"gate_id": "g1", "reason": "缺证据"}
    ) == 2

    assert _turn_seq(conn) == 2


@pytest.mark.parametrize("event", [TurnEvent.PLAN_VALIDATED, TurnEvent.STEP_STARTED])
def test_transition_events_are_refused(
    conn: sqlite3.Connection, event: TurnEvent
) -> None:
    assert event not in NON_TRANSITION_EVENTS

    with pytest.raises(SchedulerError) as excinfo:
        append_event_in_txn(conn, "t1", event, {})

    assert excinfo.value.code is SchedulerErrorCode.INVALID_TRANSITION
    assert _turn_seq(conn) == 0


def test_unknown_turn_is_refused(conn: sqlite3.Connection) -> None:
    with pytest.raises(SchedulerError) as excinfo:
        append_event_in_txn(
            conn, "missing", TurnEvent.HINT_SHOWN, {"level": 2, "order_no": 1}
        )

    assert excinfo.value.code is SchedulerErrorCode.INVALID_TRANSITION


@pytest.mark.parametrize(
    "payload",
    [
        {"level": 0, "order_no": 1},
        {"level": 4, "order_no": 1},
        {"level": 1, "order_no": 0},
        {"level": 1},
        {"level": "high", "order_no": 1},
    ],
)
def test_invalid_hint_payload_is_refused(
    conn: sqlite3.Connection, payload: dict[str, object]
) -> None:
    with pytest.raises(Exception):
        append_event_in_txn(conn, "t1", TurnEvent.HINT_SHOWN, payload)

    assert _turn_seq(conn) == 0


def test_standalone_append_commits(conn: sqlite3.Connection) -> None:
    conn.commit()
    conn.close()
    seq = append_event(
        "t1", TurnEvent.HINT_SHOWN, {"level": 3, "order_no": 2}
    )

    assert seq == 1
    reopened = api_db.get_connection()
    try:
        assert _turn_seq(reopened) == 1
    finally:
        reopened.close()


def test_gate_rejected_reason_is_bounded(conn: sqlite3.Connection) -> None:
    with pytest.raises(Exception):
        append_event_in_txn(
            conn, "t1", TurnEvent.GATE_REJECTED, {"gate_id": "g1", "reason": "x" * 201}
        )
