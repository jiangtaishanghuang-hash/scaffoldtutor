from __future__ import annotations

import json
import os
import random
import sqlite3
import subprocess
import sys
import threading
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

import scheduler
from api.db import get_connection, init_db
from models import TurnStatus
from scheduler.enums import (
    NON_TRANSITION_EVENTS,
    GuardMode,
    SchedulerErrorCode,
    StepStatus,
    TransitionCode,
    TurnEvent,
)
from scheduler.engine import apply_event, create_turn
from scheduler.errors import ERROR_MESSAGES, SchedulerError
from scheduler.guards import GUARDS, TransitionContext
from scheduler.payloads import (
    StepCompletedPayload,
)
from scheduler.resume import (
    StoredEvent,
    replay_events,
    resume_turn,
    verify_consistency,
)
from scheduler.transitions import lookup, rejection_code

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture()
def db(tmp_path, monkeypatch):
    monkeypatch.setenv("DB_PATH", str(tmp_path / "t.db"))
    assert init_db()


def snapshot(turn_id):
    conn = get_connection()
    try:
        row = conn.execute(
            "SELECT status, seq FROM turns WHERE turn_id = ?", (turn_id,)
        ).fetchone()
        events = conn.execute(
            "SELECT COUNT(*) c FROM events WHERE turn_id = ?", (turn_id,)
        ).fetchone()["c"]
        steps = conn.execute(
            "SELECT order_no, status FROM steps WHERE turn_id = ? ORDER BY order_no",
            (turn_id,),
        ).fetchall()
        turn = None if row is None else (row["status"], row["seq"])
        return turn, events, tuple((r["order_no"], r["status"]) for r in steps)
    finally:
        conn.close()


def current_seq(turn_id):
    conn = get_connection()
    try:
        row = conn.execute(
            "SELECT seq FROM turns WHERE turn_id = ?", (turn_id,)
        ).fetchone()
        return None if row is None else row["seq"]
    finally:
        conn.close()


def step_status(turn_id, order_no):
    conn = get_connection()
    try:
        row = conn.execute(
            "SELECT status FROM steps WHERE turn_id = ? AND order_no = ?",
            (turn_id, order_no),
        ).fetchone()
        return None if row is None else row["status"]
    finally:
        conn.close()


def next_apply(turn_id, event, payload, event_id=None):
    return apply_event(
        turn_id,
        event,
        payload,
        expected_seq=current_seq(turn_id),
        event_id=event_id,
    )


def add_steps(turn_id, orders, status="PENDING"):
    conn = get_connection()
    try:
        with conn:
            for order in orders:
                conn.execute(
                    "INSERT INTO steps(step_id, turn_id, status, order_no, created_at) "
                    "VALUES (?, ?, ?, ?, 'now')",
                    (str(uuid.uuid4()), turn_id, status, order),
                )
    finally:
        conn.close()


def add_gate(turn_id, gate_id, submitted=False):
    conn = get_connection()
    try:
        with conn:
            conn.execute(
                "INSERT INTO gates(gate_id, turn_id, state, submitted_at) "
                "VALUES (?, ?, ?, ?)",
                (
                    gate_id,
                    turn_id,
                    "RESOLVED" if submitted else "PENDING_GATE",
                    "now" if submitted else None,
                ),
            )
    finally:
        conn.close()


def submit_gate(gate_id):
    conn = get_connection()
    try:
        with conn:
            conn.execute(
                "UPDATE gates SET submitted_at = 'now', state = 'RESOLVED' "
                "WHERE gate_id = ?",
                (gate_id,),
            )
    finally:
        conn.close()


def new_turn():
    return create_turn("stu-1", "topic")


def to_ready(turn_id, orders=(1, 2)):
    add_steps(turn_id, orders)
    return next_apply(
        turn_id, TurnEvent.PLAN_VALIDATED, {"plan_id": "p1", "plan_version": 1}
    )


def to_running(turn_id, orders=(1, 2)):
    to_ready(turn_id, orders)
    return next_apply(turn_id, TurnEvent.STEP_STARTED, {"order_no": 1})


def to_pending_gate(turn_id, gate_id="g1"):
    to_running(turn_id)
    add_gate(turn_id, gate_id)
    return next_apply(
        turn_id,
        TurnEvent.STEP_COMPLETED,
        {"order_no": 1, "has_next": True, "next_is_gate": True, "next_order_no": 2},
    )


def to_done(turn_id, gate_id="g1"):
    to_pending_gate(turn_id, gate_id)
    submit_gate(gate_id)
    return next_apply(
        turn_id,
        TurnEvent.GATE_RESOLVED,
        {"gate_id": gate_id, "gate_submitted": True, "has_next": False},
    )


def to_failed(turn_id):
    return next_apply(turn_id, TurnEvent.TURN_FAILED, {"reason": "boom"})


def test_ST01_tr01_turn_created(db):
    result = new_turn()
    assert result.state is TurnStatus.DRAFT
    assert result.seq == 1
    turn, events, steps = snapshot(result.turn_id)
    assert turn == ("DRAFT", 1)
    assert events == 1
    assert steps == ()


def test_ST01_tr02_plan_validated(db):
    turn_id = new_turn().turn_id
    add_steps(turn_id, [1, 2])
    result = next_apply(
        turn_id, TurnEvent.PLAN_VALIDATED, {"plan_id": "p1", "plan_version": 1}
    )
    assert result.state is TurnStatus.READY
    assert result.seq == 2
    assert snapshot(turn_id)[:2] == (("READY", 2), 2)


def test_ST01_tr03_step_started(db):
    turn_id = new_turn().turn_id
    to_ready(turn_id)
    result = next_apply(turn_id, TurnEvent.STEP_STARTED, {"order_no": 1})
    assert result.state is TurnStatus.RUNNING
    assert result.seq == 3
    assert step_status(turn_id, 1) == "RUNNING"


def test_ST01_tr04_step_completed_plain_next(db):
    turn_id = new_turn().turn_id
    to_running(turn_id)
    result = next_apply(
        turn_id,
        TurnEvent.STEP_COMPLETED,
        {"order_no": 1, "has_next": True, "next_order_no": 2},
    )
    assert result.state is TurnStatus.RUNNING
    assert result.seq == 4
    assert step_status(turn_id, 1) == "DONE"
    assert step_status(turn_id, 2) == "RUNNING"


def test_ST01_tr05_step_completed_gate(db):
    turn_id = new_turn().turn_id
    to_running(turn_id)
    add_gate(turn_id, "g1")
    result = next_apply(
        turn_id,
        TurnEvent.STEP_COMPLETED,
        {"order_no": 1, "has_next": True, "next_is_gate": True, "next_order_no": 2},
    )
    assert result.state is TurnStatus.PENDING_GATE
    assert result.seq == 4
    assert step_status(turn_id, 1) == "DONE"
    assert step_status(turn_id, 2) == "PENDING"


def test_ST01_tr06_step_completed_no_next(db):
    turn_id = new_turn().turn_id
    to_running(turn_id, orders=(1,))
    result = next_apply(
        turn_id, TurnEvent.STEP_COMPLETED, {"order_no": 1, "has_next": False}
    )
    assert result.state is TurnStatus.DONE
    assert result.seq == 4
    assert step_status(turn_id, 1) == "DONE"


def test_ST01_tr07_gate_resolved_with_next(db):
    turn_id = new_turn().turn_id
    to_pending_gate(turn_id)
    submit_gate("g1")
    result = next_apply(
        turn_id,
        TurnEvent.GATE_RESOLVED,
        {"gate_id": "g1", "gate_submitted": True, "has_next": True, "next_order_no": 2},
    )
    assert result.state is TurnStatus.RUNNING
    assert result.seq == 5
    assert step_status(turn_id, 2) == "RUNNING"


def test_ST01_tr08_gate_resolved_no_next(db):
    turn_id = new_turn().turn_id
    to_pending_gate(turn_id)
    submit_gate("g1")
    before_steps = snapshot(turn_id)[2]
    result = next_apply(
        turn_id,
        TurnEvent.GATE_RESOLVED,
        {"gate_id": "g1", "gate_submitted": True, "has_next": False},
    )
    assert result.state is TurnStatus.DONE
    assert result.seq == 5
    assert snapshot(turn_id)[2] == before_steps


@pytest.mark.parametrize(
    "builder",
    [lambda tid: None, to_ready, to_running, to_pending_gate],
    ids=["DRAFT", "READY", "RUNNING", "PENDING_GATE"],
)
def test_ST01_tr09_to_tr12_turn_failed(db, builder):
    turn_id = new_turn().turn_id
    builder(turn_id)
    before = current_seq(turn_id)
    before_events = snapshot(turn_id)[1]
    result = next_apply(turn_id, TurnEvent.TURN_FAILED, {"reason": "boom"})
    assert result.state is TurnStatus.FAILED
    assert result.seq == before + 1
    assert snapshot(turn_id)[:2] == (("FAILED", before + 1), before_events + 1)


@pytest.mark.parametrize(
    "builder,event,payload,code",
    [
        (lambda tid: None, TurnEvent.STEP_STARTED, {"order_no": 1}, SchedulerErrorCode.PLAN_NOT_VALIDATED),
        (lambda tid: None, TurnEvent.STEP_COMPLETED, {"order_no": 1, "has_next": False}, SchedulerErrorCode.PLAN_NOT_VALIDATED),
        (to_pending_gate, TurnEvent.STEP_STARTED, {"order_no": 2}, SchedulerErrorCode.GATE_NOT_RESOLVED),
        (to_pending_gate, TurnEvent.STEP_COMPLETED, {"order_no": 1, "has_next": False}, SchedulerErrorCode.GATE_NOT_RESOLVED),
        (to_done, TurnEvent.TURN_FAILED, {"reason": "x"}, SchedulerErrorCode.TERMINAL_STATE),
        (to_failed, TurnEvent.PLAN_VALIDATED, {"plan_id": "p1", "plan_version": 1}, SchedulerErrorCode.TERMINAL_STATE),
        (lambda tid: None, TurnEvent.GATE_RESOLVED, {"gate_submitted": True, "has_next": False}, SchedulerErrorCode.INVALID_TRANSITION),
        (to_ready, TurnEvent.PLAN_VALIDATED, {"plan_id": "p1", "plan_version": 1}, SchedulerErrorCode.INVALID_TRANSITION),
    ],
    ids=[
        "DRAFT_STEP_STARTED",
        "DRAFT_STEP_COMPLETED",
        "PENDING_GATE_STEP_STARTED",
        "PENDING_GATE_STEP_COMPLETED",
        "DONE_ANY",
        "FAILED_ANY",
        "DRAFT_GATE_RESOLVED",
        "READY_PLAN_VALIDATED",
    ],
)
def test_ST02_matrix_outside_rejected(db, builder, event, payload, code):
    turn_id = new_turn().turn_id
    builder(turn_id)
    before = snapshot(turn_id)
    with pytest.raises(SchedulerError) as exc:
        next_apply(turn_id, event, payload)
    assert exc.value.code is code
    assert snapshot(turn_id) == before


def test_ST02_unknown_event_rejected(db):
    turn_id = new_turn().turn_id
    before = snapshot(turn_id)
    with pytest.raises(SchedulerError) as exc:
        next_apply(turn_id, "FOO", {})
    assert exc.value.code is SchedulerErrorCode.INVALID_TRANSITION
    assert snapshot(turn_id) == before


def test_ST03_all_combinations_covered():
    states = [None, *TurnStatus]
    events = list(TurnEvent)
    # 7 种状态（含"未知"）× 16 种事件：枚举扩容后必须整体重扫一遍，
    # 免得新事件悄悄绕开"要么有迁移、要么有拒绝码"的约束。
    assert len(states) * len(events) == 112
    for state in states:
        for event in events:
            candidates = lookup(state, event)
            if event in NON_TRANSITION_EVENTS:
                # 非迁移事件不参与状态机，只能走 scheduler.events 写入。
                assert candidates == ()
                continue
            if state in (TurnStatus.DONE, TurnStatus.FAILED):
                assert candidates == ()
                assert rejection_code(state, event) is SchedulerErrorCode.TERMINAL_STATE
                continue
            if candidates:
                assert all(item.from_state is state for item in candidates)
                assert all(item.event is event for item in candidates)
            else:
                assert rejection_code(state, event) is not None


class _Gates:
    def __init__(self, rows):
        self.rows = rows

    def submitted(self, gate_id):
        return any(gid == gate_id and ok for gid, ok in self.rows)

    def unsubmitted_exists(self):
        return any(not ok for _, ok in self.rows)

    def belongs_to_turn(self, gate_id):
        return any(gid == gate_id for gid, _ in self.rows)

    def any_exists(self):
        return bool(self.rows)


class _Steps:
    def __init__(self, statuses):
        self.statuses = statuses

    def exists(self, order_no):
        return order_no in self.statuses

    def next_order_no(self, order_no):
        after = [o for o in self.statuses if o > order_no]
        return min(after) if after else None

    def status(self, order_no):
        return self.statuses.get(order_no)


def _ctx(payload, gates=None, steps=None, mode=GuardMode.ONLINE):
    return TransitionContext(
        turn_id="t1",
        from_state=TurnStatus.RUNNING,
        turn_seq=3,
        payload=payload,
        gate_lookup=gates or _Gates([]),
        step_lookup=steps or _Steps({1: StepStatus.RUNNING, 2: StepStatus.PENDING}),
        mode=mode,
        turn_exists=True,
    )


def test_ST04_guards_are_mutually_exclusive():
    steps_one = _Steps({1: StepStatus.RUNNING, 2: StepStatus.PENDING})
    cases = [
        (StepCompletedPayload(order_no=1, has_next=False), TransitionCode.TR_06),
        (
            StepCompletedPayload(
                order_no=1, has_next=True, next_is_gate=True, next_order_no=2
            ),
            TransitionCode.TR_05,
        ),
        (
            StepCompletedPayload(
                order_no=1, has_next=True, next_is_gate=False, next_order_no=2
            ),
            TransitionCode.TR_04,
        ),
    ]
    for payload, expected in cases:
        steps = _Steps({1: StepStatus.RUNNING}) if not payload.has_next else steps_one
        matched = [
            item.code
            for item in lookup(TurnStatus.RUNNING, TurnEvent.STEP_COMPLETED)
            if GUARDS[item.guard](
                _ctx(payload, gates=_Gates([("g1", False)]), steps=steps)
            ).ok
        ]
        assert matched == [expected]

    invalid = StepCompletedPayload(order_no=1, has_next=False, next_is_gate=True)
    results = [
        GUARDS[item.guard](_ctx(invalid, gates=_Gates([("g1", False)]), steps=steps_one))
        for item in lookup(TurnStatus.RUNNING, TurnEvent.STEP_COMPLETED)
    ]
    assert all(result.ok is False for result in results)
    assert all(result.code is SchedulerErrorCode.GUARD_FAILED for result in results)


def test_ST04_transition_order_is_stable():
    assert [item.code for item in lookup(TurnStatus.RUNNING, TurnEvent.STEP_COMPLETED)] == [
        TransitionCode.TR_06,
        TransitionCode.TR_05,
        TransitionCode.TR_04,
    ]
    assert [
        item.code for item in lookup(TurnStatus.PENDING_GATE, TurnEvent.GATE_RESOLVED)
    ] == [TransitionCode.TR_14, TransitionCode.TR_08, TransitionCode.TR_07]
    assert [
        item.code for item in lookup(TurnStatus.DRAFT, TurnEvent.PLAN_VALIDATED)
    ] == [TransitionCode.TR_13, TransitionCode.TR_02]


def test_ST05_gate_blocks_progress_until_submitted(db):
    turn_id = new_turn().turn_id
    to_pending_gate(turn_id)
    before = snapshot(turn_id)
    for event, payload in (
        (TurnEvent.STEP_STARTED, {"order_no": 2}),
        (TurnEvent.STEP_COMPLETED, {"order_no": 1, "has_next": False}),
        (
            TurnEvent.GATE_RESOLVED,
            {"gate_id": "g1", "gate_submitted": True, "has_next": False},
        ),
    ):
        with pytest.raises(SchedulerError) as exc:
            next_apply(turn_id, event, payload)
        assert exc.value.code is SchedulerErrorCode.GATE_NOT_RESOLVED
        assert snapshot(turn_id) == before

    submit_gate("g1")
    result = next_apply(
        turn_id,
        TurnEvent.GATE_RESOLVED,
        {"gate_id": "g1", "gate_submitted": True, "has_next": False},
    )
    assert result.state is TurnStatus.DONE


def test_ST05_gate_belongs_to_turn_and_no_gate_row(db):
    turn_id = new_turn().turn_id
    to_pending_gate(turn_id)
    other_turn = new_turn().turn_id
    add_gate(other_turn, "g-other", submitted=True)
    with pytest.raises(SchedulerError) as exc:
        next_apply(
            turn_id,
            TurnEvent.GATE_RESOLVED,
            {"gate_id": "g-other", "gate_submitted": True, "has_next": False},
        )
    assert exc.value.code is SchedulerErrorCode.GATE_NOT_RESOLVED

    conn = get_connection()
    try:
        with conn:
            conn.execute("DELETE FROM gates WHERE turn_id = ?", (turn_id,))
    finally:
        conn.close()
    with pytest.raises(SchedulerError) as exc:
        next_apply(
            turn_id,
            TurnEvent.GATE_RESOLVED,
            {"gate_submitted": True, "has_next": False},
        )
    assert exc.value.code is SchedulerErrorCode.GATE_NOT_RESOLVED
    assert snapshot(turn_id)[0] == ("PENDING_GATE", 4)


class _FailingStepsUpdate:
    def __init__(self, conn):
        self._conn = conn

    def execute(self, sql, params=()):
        if sql.lstrip().upper().startswith("UPDATE STEPS"):
            raise sqlite3.OperationalError("injected steps failure")
        return self._conn.execute(sql, params)

    def __getattr__(self, name):
        return getattr(self._conn, name)


def test_ST06_three_tables_rollback_together(db):
    turn_id = new_turn().turn_id
    to_ready(turn_id)
    before = snapshot(turn_id)

    def factory():
        return _FailingStepsUpdate(get_connection())

    with pytest.raises(SchedulerError) as exc:
        apply_event(
            turn_id,
            TurnEvent.STEP_STARTED,
            {"order_no": 1},
            expected_seq=2,
            conn_factory=factory,
        )
    assert exc.value.code is SchedulerErrorCode.STORAGE_UNAVAILABLE
    assert snapshot(turn_id) == before
    assert step_status(turn_id, 1) == "PENDING"


ST07_SCRIPT = """
import os, sys
sys.path.insert(0, {root!r})
from api.db import get_connection, init_db
from scheduler.engine import apply_event, create_turn
from scheduler.enums import TurnEvent
init_db()
create_turn("s", "t", turn_id="T")
conn = get_connection()
conn.execute("INSERT INTO steps(step_id, turn_id, status, order_no, created_at) VALUES ('s1', 'T', 'PENDING', 1, 'now')")
conn.execute("INSERT INTO steps(step_id, turn_id, status, order_no, created_at) VALUES ('s2', 'T', 'PENDING', 2, 'now')")
conn.commit()
conn.close()
apply_event("T", TurnEvent.PLAN_VALIDATED, {{"plan_id": "p1", "plan_version": 1}}, expected_seq=1)
apply_event("T", TurnEvent.STEP_STARTED, {{"order_no": 1}}, expected_seq=2)
apply_event("T", TurnEvent.STEP_COMPLETED, {{"order_no": 1, "has_next": True, "next_order_no": 2}}, expected_seq=3)
apply_event("T", TurnEvent.STEP_COMPLETED, {{"order_no": 2, "has_next": False}}, expected_seq=4)
os._exit(0)
"""

ST07_ABORT_SCRIPT = """
import os, sys
sys.path.insert(0, {root!r})
from api.db import get_connection, init_db
from scheduler.engine import create_turn
init_db()
create_turn("s", "t", turn_id="U")
conn = get_connection()
conn.execute("BEGIN IMMEDIATE")
conn.execute("INSERT INTO events(event_id, turn_id, type, payload, seq, created_at) VALUES ('e999', 'U', 'PLAN_VALIDATED', '{{}}', 2, 'now')")
os._exit(0)
"""


def _run_script(script):
    env = dict(os.environ)
    env["DB_PATH"] = os.environ["DB_PATH"]
    subprocess.run(
        [sys.executable, "-c", script.format(root=str(ROOT))],
        env=env,
        cwd=str(ROOT),
        check=True,
        timeout=60,
    )


def test_ST07_resume_after_process_killed(db):
    _run_script(ST07_SCRIPT)
    result = resume_turn("T")
    turn, events, _ = snapshot("T")
    assert turn == ("DONE", 5)
    assert events == 5
    assert result.consistent
    assert (result.state.value, result.seq) == turn


def test_ST07_uncommitted_transaction_leaves_no_trace(db):
    _run_script(ST07_ABORT_SCRIPT)
    turn, events, _ = snapshot("U")
    assert turn == ("DRAFT", 1)
    assert events == 1
    assert resume_turn("U").consistent


def test_ST08_idempotent_event_id(db):
    turn_id = new_turn().turn_id
    add_steps(turn_id, [1])
    event_id = str(uuid.uuid4())
    first = apply_event(
        turn_id,
        TurnEvent.PLAN_VALIDATED,
        {"plan_id": "p1", "plan_version": 1},
        expected_seq=1,
        event_id=event_id,
    )
    second = apply_event(
        turn_id,
        TurnEvent.PLAN_VALIDATED,
        {"plan_id": "p1", "plan_version": 1},
        expected_seq=1,
        event_id=event_id,
    )
    assert first.applied is True and first.seq == 2
    assert second.applied is False and second.seq == 2
    assert snapshot(turn_id)[:2] == (("READY", 2), 2)


def test_ST09_concurrent_distinct_events_only_one_wins(db):
    turn_id = new_turn().turn_id
    barrier = threading.Barrier(2)

    def worker(event_id):
        barrier.wait()
        try:
            return apply_event(
                turn_id,
                TurnEvent.PLAN_VALIDATED,
                {"plan_id": "p1", "plan_version": 1},
                expected_seq=1,
                event_id=event_id,
            )
        except SchedulerError as exc:
            return exc

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(worker, [str(uuid.uuid4()), str(uuid.uuid4())]))

    wins = [item for item in results if not isinstance(item, SchedulerError)]
    loses = [item for item in results if isinstance(item, SchedulerError)]
    assert len(wins) == 1 and wins[0].applied is True
    assert len(loses) == 1 and loses[0].code is SchedulerErrorCode.SEQ_CONFLICT
    assert snapshot(turn_id)[:2] == (("READY", 2), 2)


def test_ST09_concurrent_same_event_id_takes_effect_once(db):
    turn_id = new_turn().turn_id
    event_id = str(uuid.uuid4())
    barrier = threading.Barrier(2)

    def worker(_):
        barrier.wait()
        try:
            return apply_event(
                turn_id,
                TurnEvent.PLAN_VALIDATED,
                {"plan_id": "p1", "plan_version": 1},
                expected_seq=1,
                event_id=event_id,
            )
        except SchedulerError as exc:
            return exc

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(worker, [0, 1]))

    for item in results:
        if isinstance(item, SchedulerError):
            assert item.code is SchedulerErrorCode.SEQ_CONFLICT

    assert sum(1 for item in results if not isinstance(item, SchedulerError) and item.applied) == 1
    assert snapshot(turn_id)[:2] == (("READY", 2), 2)


def test_ST10_turn_without_events_is_inconsistent(db):
    """合法回合必由 TURN_CREATED 开篇；无事件的回合一律视为不一致。"""
    turn_id = str(uuid.uuid4())
    conn = get_connection()
    try:
        with conn:
            conn.execute(
                "INSERT INTO turns(turn_id, student_id, topic, status, seq, "
                "created_at, updated_at) VALUES (?, 's', 't', 'DRAFT', 0, 'now', 'now')",
                (turn_id,),
            )
    finally:
        conn.close()

    with pytest.raises(SchedulerError) as exc:
        resume_turn(turn_id)
    assert exc.value.code is SchedulerErrorCode.STATE_INCONSISTENT
    assert exc.value.seq == 1

    result = verify_consistency(turn_id)
    assert result.consistent is False
    assert result.event_count == 0
    assert result.first_divergence == 1


def test_ST11_gap_detected_and_duplicate_seq_rejected(db):
    turn_id = str(uuid.uuid4())
    conn = get_connection()
    try:
        with conn:
            conn.execute(
                "INSERT INTO turns(turn_id, student_id, topic, status, seq, "
                "created_at, updated_at) VALUES (?, 's', 't', 'READY', 3, 'now', 'now')",
                (turn_id,),
            )
            conn.execute(
                "INSERT INTO events(event_id, turn_id, type, payload, seq, created_at) "
                "VALUES (?, ?, 'TURN_CREATED', ?, 1, 'now')",
                (
                    str(uuid.uuid4()),
                    turn_id,
                    json.dumps({"student_id": "s", "topic": "t"}),
                ),
            )
            conn.execute(
                "INSERT INTO events(event_id, turn_id, type, payload, seq, created_at) "
                "VALUES (?, ?, 'PLAN_VALIDATED', ?, 3, 'now')",
                (
                    str(uuid.uuid4()),
                    turn_id,
                    json.dumps({"plan_id": "p1", "plan_version": 1}),
                ),
            )
    finally:
        conn.close()

    with pytest.raises(SchedulerError) as exc:
        resume_turn(turn_id)
    assert exc.value.code is SchedulerErrorCode.STATE_INCONSISTENT
    assert exc.value.seq == 3
    assert verify_consistency(turn_id).consistent is False

    conn = get_connection()
    try:
        with pytest.raises(sqlite3.IntegrityError):
            with conn:
                conn.execute(
                    "INSERT INTO events(event_id, turn_id, type, payload, seq, created_at) "
                    "VALUES (?, ?, 'TURN_FAILED', '{}', 3, 'now')",
                    (str(uuid.uuid4()), turn_id),
                )
    finally:
        conn.close()


def test_ST12_replay_is_deterministic():
    events = [
        StoredEvent(1, "TURN_CREATED", {"student_id": "s", "topic": "t"}),
        StoredEvent(2, "PLAN_VALIDATED", {"plan_id": "p1", "plan_version": 1}),
        StoredEvent(3, "STEP_STARTED", {"order_no": 1}),
        StoredEvent(
            4,
            "STEP_COMPLETED",
            {"order_no": 1, "has_next": True, "next_order_no": 2},
        ),
        StoredEvent(5, "STEP_COMPLETED", {"order_no": 2, "has_next": False}),
    ]
    baseline = replay_events(events)
    assert baseline.ok and baseline.state is TurnStatus.DONE
    for _ in range(5):
        assert replay_events(events) == baseline

    shuffled = list(events)
    random.Random(7).shuffle(shuffled)
    assert replay_events(shuffled) == baseline


def test_ST13_events_are_append_only():
    for path in sorted((ROOT / "scheduler").glob("*.py")):
        text = path.read_text(encoding="utf-8").upper()
        assert "UPDATE EVENTS" not in text
        assert "DELETE FROM EVENTS" not in text
        assert "DROP TABLE" not in text
    forbidden = ("delete", "remove", "drop", "rewrite", "update_event")
    assert not any(
        name for name in scheduler.__all__ if any(word in name.lower() for word in forbidden)
    )
    for name in (
        "create_turn",
        "apply_event",
        "resume_turn",
        "verify_consistency",
        "lookup",
        "replay_events",
    ):
        assert name in scheduler.__all__


def test_ST14_error_messages_do_not_leak_internals(db):
    draft = new_turn().turn_id

    pending = new_turn().turn_id
    to_pending_gate(pending)
    done = new_turn().turn_id
    to_done(done, gate_id="g-done")
    failed = new_turn().turn_id
    to_failed(failed)

    def capture(fn):
        with pytest.raises(SchedulerError) as exc:
            fn()
        return exc.value

    errors = {
        SchedulerErrorCode.INVALID_TRANSITION: capture(
            lambda: apply_event(
                "missing", TurnEvent.TURN_FAILED, {"reason": "x"}, expected_seq=1
            )
        ),
        SchedulerErrorCode.GUARD_FAILED: capture(
            lambda: create_turn("   ", "topic")
        ),
        SchedulerErrorCode.PLAN_NOT_VALIDATED: capture(
            lambda: apply_event(
                draft, TurnEvent.STEP_STARTED, {"order_no": 1}, expected_seq=1
            )
        ),
        SchedulerErrorCode.GATE_NOT_RESOLVED: capture(
            lambda: apply_event(
                pending, TurnEvent.STEP_STARTED, {"order_no": 2}, expected_seq=4
            )
        ),
        SchedulerErrorCode.TERMINAL_STATE: capture(
            lambda: apply_event(
                done, TurnEvent.TURN_FAILED, {"reason": "x"}, expected_seq=5
            )
        ),
        SchedulerErrorCode.SEQ_CONFLICT: capture(
            lambda: apply_event(
                failed, TurnEvent.TURN_FAILED, {"reason": "x"}, expected_seq=99
            )
        ),
        SchedulerErrorCode.STORAGE_UNAVAILABLE: capture(
            lambda: create_turn(
                "s",
                "t",
                conn_factory=lambda: (_ for _ in ()).throw(
                    sqlite3.OperationalError("unable to open database file")
                ),
            )
        ),
    }

    corrupt = new_turn().turn_id
    conn = get_connection()
    try:
        with conn:
            conn.execute("UPDATE turns SET status = 'RUNNING' WHERE turn_id = ?", (corrupt,))
    finally:
        conn.close()
    errors[SchedulerErrorCode.STATE_INCONSISTENT] = capture(
        lambda: resume_turn(corrupt)
    )

    replay_only = {
        SchedulerErrorCode.REPLAY_TARGET_INVALID,
        SchedulerErrorCode.REPLAY_TARGET_UNREACHABLE,
    }
    # 这两个码由回放报告层与接口层抛出，不在 scheduler 三入口的触发面上，
    # 改由 tests/test_turn_replay_api.py::A-05 / A-07 覆盖。
    assert set(errors) == set(SchedulerErrorCode) - replay_only
    for code, error in errors.items():
        assert error.code is code
        assert error.message == ERROR_MESSAGES[code]
        for forbidden in ("SELECT", "INSERT", "UPDATE", "DELETE", "sqlite", ".db", "Traceback", ":\\"):
            assert forbidden not in error.message

    assert all(code in ERROR_MESSAGES for code in SchedulerErrorCode)

class _ConflictingConnection:
    def __init__(self, real, failure):
        self._real = real
        self._failure = failure

    @property
    def in_transaction(self):
        return self._real.in_transaction

    def execute(self, sql, params=()):
        if sql.lstrip().upper().startswith("INSERT INTO TURNS"):
            raise sqlite3.IntegrityError(str(self._failure))
        return self._real.execute(sql, params)

    def commit(self):
        return self._real.commit()

    def rollback(self):
        return self._real.rollback()

    def close(self):
        return self._real.close()


def _close_quietly(conn):
    try:
        conn.close()
    except sqlite3.Error:
        pass


def test_create_turn_integrity_conflict_reads_back_existing(db):
    first = create_turn("stu-1", "topic-original", client_request_id="key-A")
    assert first.applied is True
    assert snapshot(first.turn_id)[1] == 1

    real = get_connection()
    proxy = _ConflictingConnection(
        real,
        "UNIQUE constraint failed: turns.student_id, turns.client_request_id",
    )
    try:
        result = create_turn(
            "stu-1",
            "topic-replayed",
            client_request_id="key-A",
            conn_factory=lambda: proxy,
        )
    finally:
        _close_quietly(real)

    assert result.applied is False
    assert result.turn_id == first.turn_id
    assert result.seq == 1
    assert snapshot(first.turn_id)[1] == 1


def test_non_idempotency_integrity_error_maps_to_state_inconsistent(db):
    real = get_connection()
    proxy = _ConflictingConnection(
        real,
        "UNIQUE constraint failed: steps.turn_id, steps.order_no",
    )
    try:
        with pytest.raises(SchedulerError) as exc:
            create_turn(
                "stu-1",
                "topic",
                client_request_id="key-A",
                conn_factory=lambda: proxy,
            )
    finally:
        _close_quietly(real)

    assert exc.value.code is SchedulerErrorCode.STATE_INCONSISTENT