"""T-04/T-05：回合回放报告的领域层单测（L-01 ~ L-12）。

覆盖：空流、末态吻合、目标前缀截断、SEQ_GAP、PAYLOAD_INVALID、
GUARD_UNSATISFIED、FINAL_STATE_MISMATCH（状态/序号两种）、非迁移事件全覆盖、
确定性、乱序输入、回调次数 == 事件条数、目标序号守卫、窗口分页。
"""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Iterator, Sequence

import pytest

from api import db as api_db
from models import TurnStatus
from scheduler.enums import DivergenceReason, SchedulerErrorCode
from scheduler.errors import SchedulerError
from scheduler.replay import (
    ReplayReport,
    ReplayWindow,
    build_timeline_entries,
    replay_turn_at,
)
from scheduler.resume import StoredEvent, replay_events

TS = "2026-01-01T00:00:00+00:00"

TURN_INSERT = (
    "INSERT INTO turns (turn_id, student_id, topic, status, seq, "
    "created_at, updated_at) VALUES (?, 's1', 'topic', ?, ?, ?, ?)"
)
EVENT_INSERT = (
    "INSERT INTO events (event_id, turn_id, type, payload, seq, created_at) "
    "VALUES (?, ?, ?, ?, ?, ?)"
)

VALID_PLAN = {
    "plan_id": "p1",
    "plan_version": 1,
    "nodes": [
        {"node_id": "n1", "node_ref": "r1"},
        {"node_id": "n2", "node_ref": "r2"},
    ],
    "dependencies": [{"from_node": "n1", "to_node": "n2"}],
}

# 一条能走到底的合法链：DRAFT → READY → RUNNING → RUNNING → DONE
FULL_CHAIN: tuple[tuple[str, dict[str, object]], ...] = (
    ("TURN_CREATED", {"student_id": "s1", "topic": "t"}),
    ("PLAN_VALIDATED", VALID_PLAN),
    ("STEP_STARTED", {"order_no": 1}),
    ("STEP_COMPLETED", {"order_no": 1, "has_next": True, "next_order_no": 2}),
    ("STEP_COMPLETED", {"order_no": 2, "has_next": False}),
)

NON_TRANSITION_CHAIN: tuple[tuple[str, dict[str, object]], ...] = (
    ("TURN_CREATED", {"student_id": "s1", "topic": "t"}),
    ("STEP_CREATED", {"order_no": 1, "node_ref": "r1"}),
    ("GATE_CREATED", {"order_no": 2, "gate_id": "g1"}),
    ("HINT_SHOWN", {"level": 1, "order_no": 2, "gate_id": "g1"}),
    ("GATE_REJECTED", {"gate_id": "g1", "reason": "再想想"}),
    ("EVALUATION_INVALIDATED", {"evaluation_id": "e1", "reason": "bad ref"}),
)


@pytest.fixture()
def conn(tmp_path, monkeypatch) -> Iterator[sqlite3.Connection]:
    monkeypatch.setenv("DB_PATH", str(tmp_path / "replay.db"))
    assert api_db.init_db() is True
    connection = api_db.get_connection()
    yield connection
    connection.close()


def _seed(
    conn: sqlite3.Connection,
    chain: Sequence[tuple[str, dict[str, object]]],
    *,
    turn_id: str = "t1",
    status: str = "DONE",
    seq: int | None = None,
) -> None:
    effective_seq = len(chain) if seq is None else seq
    conn.execute(TURN_INSERT, (turn_id, status, effective_seq, TS, TS))
    for index, (event_type, payload) in enumerate(chain, start=1):
        conn.execute(
            EVENT_INSERT,
            (f"{turn_id}-e{index}", turn_id, event_type, json.dumps(payload), index, TS),
        )
    conn.commit()


def _report(
    conn: sqlite3.Connection,
    *,
    status: TurnStatus,
    seq: int,
    target: int | None = None,
    window: ReplayWindow = ReplayWindow(),
) -> ReplayReport:
    return replay_turn_at(
        "t1",
        current_status=status,
        current_seq=seq,
        target_seq=target,
        window=window,
        conn_factory=api_db.get_connection,
    )


def test_L_01_empty_turn_is_reported_as_event_empty(conn: sqlite3.Connection) -> None:
    conn.execute(TURN_INSERT, ("t1", "DRAFT", 0, TS, TS))
    conn.commit()
    report = _report(conn, status=TurnStatus.DRAFT, seq=0)
    assert report.state is None
    assert report.next_seq == 1
    assert report.event_count == 0
    assert report.consistent is False
    assert report.divergence_reason is DivergenceReason.EVENT_EMPTY
    assert report.first_divergence == 1
    assert report.matches_current is None
    assert report.entries == ()
    assert report.has_more is False


def test_L_02_full_replay_matches_current_turn(conn: sqlite3.Connection) -> None:
    _seed(conn, FULL_CHAIN)
    report = _report(conn, status=TurnStatus.DONE, seq=len(FULL_CHAIN))
    assert report.state is TurnStatus.DONE
    assert report.consistent is True
    assert report.first_divergence is None
    assert report.matches_current is True
    assert report.event_count == len(FULL_CHAIN)
    assert report.has_more is False


def test_L_03_target_prefix_truncates_and_skips_final_compare(
    conn: sqlite3.Connection,
) -> None:
    _seed(conn, FULL_CHAIN)
    report = _report(conn, status=TurnStatus.DONE, seq=len(FULL_CHAIN), target=3)
    assert report.target_seq == 3
    assert report.state is TurnStatus.RUNNING
    assert report.next_seq == 4
    assert report.consistent is True
    assert report.matches_current is None
    # 窗口与目标序号正交：目标之后的事件仍然在列，只是状态不可知。
    assert [entry.seq for entry in report.entries] == [1, 2, 3, 4, 5]
    assert [entry.to_state for entry in report.entries[3:]] == [None, None]


def test_L_04_seq_gap_reports_expected_seq(conn: sqlite3.Connection) -> None:
    _seed(conn, FULL_CHAIN[:2])
    conn.execute(
        EVENT_INSERT,
        ("t1-e4", "t1", "STEP_STARTED", json.dumps({"order_no": 1}), 4, TS),
    )
    conn.commit()
    report = _report(conn, status=TurnStatus.READY, seq=4)
    assert report.consistent is False
    assert report.divergence_reason is DivergenceReason.SEQ_GAP
    assert report.first_divergence == 3


def test_L_05_payload_invalid_marks_divergence_entry(conn: sqlite3.Connection) -> None:
    _seed(
        conn,
        (("TURN_CREATED", {"student_id": "s1", "topic": "t"}),),
        status="DRAFT",
        seq=0,
    )
    conn.execute(
        EVENT_INSERT,
        ("t1-e2", "t1", "PLAN_VALIDATED", json.dumps({"plan_id": ""}), 2, TS),
    )
    conn.commit()
    report = _report(conn, status=TurnStatus.DRAFT, seq=2)
    assert report.divergence_reason is DivergenceReason.PAYLOAD_INVALID
    assert report.first_divergence == 2
    entry = report.entries[1]
    assert entry.is_divergence is True
    assert entry.from_state == "DRAFT"
    assert entry.to_state is None


def test_L_06_guard_unsatisfied_is_reported(conn: sqlite3.Connection) -> None:
    _seed(
        conn,
        (
            ("TURN_CREATED", {"student_id": "s1", "topic": "t"}),
            ("STEP_STARTED", {"order_no": 1}),
        ),
        status="DRAFT",
    )
    report = _report(conn, status=TurnStatus.DRAFT, seq=2)
    assert report.divergence_reason is DivergenceReason.GUARD_UNSATISFIED
    assert report.first_divergence == 2
    assert report.state is TurnStatus.DRAFT


def test_L_07_final_state_mismatch_by_status(conn: sqlite3.Connection) -> None:
    _seed(conn, FULL_CHAIN, status="READY")
    report = _report(conn, status=TurnStatus.READY, seq=len(FULL_CHAIN))
    assert report.matches_current is False
    assert report.consistent is False
    assert report.divergence_reason is DivergenceReason.FINAL_STATE_MISMATCH
    assert report.first_divergence == len(FULL_CHAIN)


def test_L_08_final_state_mismatch_by_seq(conn: sqlite3.Connection) -> None:
    _seed(conn, FULL_CHAIN, seq=len(FULL_CHAIN) + 1)
    report = _report(conn, status=TurnStatus.DONE, seq=len(FULL_CHAIN) + 1)
    assert report.matches_current is False
    assert report.divergence_reason is DivergenceReason.FINAL_STATE_MISMATCH
    assert report.first_divergence == len(FULL_CHAIN) + 1


def test_L_09_non_transition_events_do_not_move_state(conn: sqlite3.Connection) -> None:
    _seed(conn, NON_TRANSITION_CHAIN, status="DRAFT")
    report = _report(conn, status=TurnStatus.DRAFT, seq=len(NON_TRANSITION_CHAIN))
    assert report.state is TurnStatus.DRAFT
    assert report.consistent is True
    assert report.event_count == len(NON_TRANSITION_CHAIN)
    assert len(report.entries) == len(NON_TRANSITION_CHAIN)
    for entry in report.entries[1:]:
        assert entry.is_transition is False
        # 前值照填（状态未变），后值必须为空：非迁移事件不产生状态迁移。
        assert entry.from_state == "DRAFT"
        assert entry.to_state is None


def test_L_10_report_is_deterministic(conn: sqlite3.Connection) -> None:
    _seed(conn, FULL_CHAIN)
    first = _report(conn, status=TurnStatus.DONE, seq=len(FULL_CHAIN))
    second = _report(conn, status=TurnStatus.DONE, seq=len(FULL_CHAIN))
    assert first == second


def test_L_11_out_of_order_events_are_sorted(conn: sqlite3.Connection) -> None:
    _seed(conn, FULL_CHAIN[:1], status="READY", seq=0)
    conn.execute(
        EVENT_INSERT,
        ("t1-e2", "t1", "PLAN_VALIDATED", json.dumps(VALID_PLAN), 2, TS),
    )
    conn.commit()
    events = [
        {"event_id": "b", "seq": 2, "type": "PLAN_VALIDATED", "payload": "{}", "created_at": TS},
        {"event_id": "a", "seq": 1, "type": "TURN_CREATED", "payload": "{}", "created_at": TS},
    ]
    entries, has_more = build_timeline_entries(
        (),
        events,
        ReplayWindow(),
        divergence_seq=None,
        divergence_reason=None,
        max_seq=2,
    )
    assert [entry.seq for entry in entries] == [1, 2]
    assert has_more is False
    report = _report(conn, status=TurnStatus.READY, seq=2)
    assert report.consistent is True


def test_L_12_callback_count_equals_event_count(conn: sqlite3.Connection) -> None:
    events = [
        StoredEvent(seq=index, type=event_type, payload=payload)
        for index, (event_type, payload) in enumerate(NON_TRANSITION_CHAIN, start=1)
    ]
    steps: list[object] = []
    replay_events(events, observe=steps.append)
    assert len(steps) == len(events)


def test_L_13_target_guards(conn: sqlite3.Connection) -> None:
    _seed(conn, FULL_CHAIN)
    with pytest.raises(SchedulerError) as invalid:
        _report(conn, status=TurnStatus.DONE, seq=4, target=0)
    assert invalid.value.code is SchedulerErrorCode.REPLAY_TARGET_INVALID

    with pytest.raises(SchedulerError) as unreachable:
        _report(conn, status=TurnStatus.DONE, seq=4, target=99)
    assert unreachable.value.code is SchedulerErrorCode.REPLAY_TARGET_UNREACHABLE
    assert "5" in str(unreachable.value)


def test_L_14_window_pagination_keeps_conclusions(conn: sqlite3.Connection) -> None:
    _seed(conn, FULL_CHAIN)
    page1 = _report(
        conn, status=TurnStatus.DONE, seq=len(FULL_CHAIN), window=ReplayWindow(limit=2)
    )
    assert [entry.seq for entry in page1.entries] == [1, 2]
    assert page1.has_more is True
    assert page1.consistent is True

    page2 = _report(
        conn,
        status=TurnStatus.DONE,
        seq=len(FULL_CHAIN),
        window=ReplayWindow(after_seq=2, limit=2),
    )
    assert [entry.seq for entry in page2.entries] == [3, 4]
    assert page2.has_more is True
    assert page2.consistent is True
    assert page2.state == page1.state
