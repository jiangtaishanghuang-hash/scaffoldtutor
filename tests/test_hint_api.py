"""T12 接口层：提示梯队、闸门提交与双盲隔离。"""

from __future__ import annotations

import json

import pytest

from api import db as api_db
from api.auth.models import Principal, Role
from api.errors import ApiError
from api.routes.hints import request_hint, submit_gate
from api.schemas import GateSubmitRequest, HintRequest

CREATED_AT = "2026-01-01T00:00:00+00:00"

STUDENT = Principal(
    user_id="s-1",
    username="s-1",
    display_name="小明",
    role=Role.STUDENT,
    class_id="c-1",
    class_name="一班",
)

OTHER_STUDENT = Principal(
    user_id="s-2",
    username="s-2",
    display_name="小红",
    role=Role.STUDENT,
    class_id="c-1",
    class_name="一班",
)


@pytest.fixture()
def db(tmp_path, monkeypatch):
    monkeypatch.setenv("DB_PATH", str(tmp_path / "hints.db"))
    assert api_db.init_db() is True
    _seed()
    yield


def _seed() -> None:
    conn = api_db.get_connection()
    try:
        with conn:
            conn.execute(
                "INSERT INTO classes (class_id, name, teacher_id, created_at) "
                "VALUES ('c-1', '一班', 't-1', ?)",
                (CREATED_AT,),
            )
            conn.execute(
                "INSERT INTO accounts (user_id, username, display_name, role, "
                "class_id, password_digest, created_at) "
                "VALUES ('s-1', 's-1', '小明', 'student', 'c-1', 'x', ?)",
                (CREATED_AT,),
            )
            conn.execute(
                "INSERT INTO accounts (user_id, username, display_name, role, "
                "class_id, password_digest, created_at) "
                "VALUES ('s-2', 's-2', '小红', 'student', 'c-1', 'x', ?)",
                (CREATED_AT,),
            )
            conn.execute(
                "INSERT INTO turns (turn_id, student_id, topic, status, seq, "
                "created_at, updated_at) "
                "VALUES ('turn-1', 's-1', '二次函数', 'RUNNING', 0, ?, ?)",
                (CREATED_AT, CREATED_AT),
            )
            conn.execute(
                "INSERT INTO steps (step_id, turn_id, node_ref, status, order_no, "
                "created_at) VALUES ('st-1', 'turn-1', 'n-1', 'RUNNING', 1, ?)",
                (CREATED_AT,),
            )
    finally:
        conn.close()


def _ask(node_ref: str | None = None, principal: Principal = STUDENT):
    return request_hint("turn-1", HintRequest(node_ref=node_ref), principal=principal)


def _count_events(event_type: str) -> int:
    conn = api_db.get_connection()
    try:
        row = conn.execute(
            "SELECT COUNT(*) AS c FROM events WHERE turn_id = 'turn-1' AND type = ?",
            (event_type,),
        ).fetchone()
        return int(row["c"])
    finally:
        conn.close()


def test_hint_ladder_opens_gate_after_second_hint(db):
    first = _ask("n-1")
    assert first.level == 1
    assert first.gate is None
    assert first.hints_remaining == 2
    assert "```" not in first.text

    second = _ask("n-1")
    assert second.level == 2
    assert second.gate is not None
    assert second.gate.checklist, "闸门应带检查清单"
    assert second.hints_remaining == 1
    assert _count_events("GATE_CREATED") == 1

    with pytest.raises(ApiError) as blocked:
        _ask("n-1")
    assert blocked.value.status_code == 409
    assert blocked.value.code == "HINT_GATE_PENDING"

    with pytest.raises(ApiError) as too_short:
        submit_gate(
            "turn-1",
            second.gate.gate_id,
            GateSubmitRequest(reflection="太短"),
            principal=STUDENT,
        )
    assert too_short.value.status_code == 422
    assert too_short.value.code == "REFLECTION_TOO_SHORT"

    submitted = submit_gate(
        "turn-1",
        second.gate.gate_id,
        GateSubmitRequest(reflection="我先判断定义域，再考虑顶点位置对最值的影响。"),
        principal=STUDENT,
    )
    assert submitted.state == "SUBMITTED"
    assert submitted.next_hint_level == 3

    third = _ask("n-1")
    assert third.level == 3
    assert third.hints_remaining == 0

    with pytest.raises(ApiError) as exhausted:
        _ask("n-1")
    assert exhausted.value.status_code == 409
    assert exhausted.value.code == "HINTS_EXHAUSTED"


def test_other_student_and_non_running_turn_are_blind_404(db):
    with pytest.raises(ApiError) as other:
        _ask(principal=OTHER_STUDENT)
    assert other.value.status_code == 404
    assert other.value.code == "TURN_NOT_FOUND"

    conn = api_db.get_connection()
    try:
        with conn:
            conn.execute("UPDATE turns SET status = 'DRAFT' WHERE turn_id = 'turn-1'")
    finally:
        conn.close()

    with pytest.raises(ApiError) as draft:
        _ask()
    assert draft.value.status_code == 409
    assert draft.value.code == "TURN_NOT_RUNNING"


def test_gate_submit_is_idempotent_safe(db):
    _ask()
    second = _ask()
    assert second.level == 2
    assert second.gate is not None

    with pytest.raises(ApiError) as forged:
        submit_gate(
            "turn-1",
            "gate-does-not-exist",
            GateSubmitRequest(reflection="我先整理已知条件，再看要求证的结论。"),
            principal=STUDENT,
        )
    assert forged.value.status_code == 404
    assert forged.value.code == "GATE_NOT_FOUND"

    body = GateSubmitRequest(reflection="我先整理已知条件，再看要求证的结论。")
    submit_gate("turn-1", second.gate.gate_id, body, principal=STUDENT)

    with pytest.raises(ApiError) as twice:
        submit_gate("turn-1", second.gate.gate_id, body, principal=STUDENT)
    assert twice.value.status_code == 409
    assert twice.value.code == "GATE_ALREADY_SUBMITTED"

    conn = api_db.get_connection()
    try:
        row = conn.execute(
            "SELECT payload_ref FROM gates WHERE gate_id = ?",
            (second.gate.gate_id,),
        ).fetchone()
    finally:
        conn.close()
    assert set(json.loads(row["payload_ref"])) == {"reflection_sha256"}, "只存摘要，不存原文"
    assert "已知条件" not in row["payload_ref"]
