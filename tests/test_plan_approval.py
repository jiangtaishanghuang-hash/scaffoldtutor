from __future__ import annotations

import json

import pytest

from api import db as api_db
from api.auth.models import Principal, Role
from api.errors import ApiError
from api.routes.turns import (
    approve_turn_plan,
    create_turn,
    reject_turn_plan,
)
from api.schemas import PlanRejectRequest, PlanVersionCreateRequest, TurnCreateRequest
from api.routes.plan_versions import create_plan_version
from scheduler.engine import apply_event
from scheduler.enums import TurnEvent

CREATED_AT = "2026-01-01T00:00:00+00:00"

STUDENT = Principal(
    user_id="stu-001",
    username="stu-001",
    display_name="stu-001",
    role=Role.STUDENT,
    class_id="cls-001",
    class_name="一班",
)
TEACHER = Principal(
    user_id="tea-001",
    username="tea-001",
    display_name="tea-001",
    role=Role.TEACHER,
    class_id="cls-001",
    class_name="一班",
)

PLAN = {
    "plan_id": "plan-1",
    "plan_version": 1,
    "nodes": [
        {"node_id": "n1", "node_ref": "kp-1", "title": "一步"},
        {"node_id": "n2", "node_ref": "kp-2", "title": "二步"},
    ],
    "dependencies": [{"from_node": "n1", "to_node": "n2"}],
    "require_plan_approval": True,
}
EDITED_PLAN = {
    "plan_id": "plan-1",
    "nodes": [{"node_id": "n1", "node_ref": "kp-1", "title": "合并后的一步"}],
    "dependencies": [],
}


@pytest.fixture()
def db(tmp_path, monkeypatch):
    monkeypatch.setenv("DB_PATH", str(tmp_path / "approval.db"))
    assert api_db.init_db() is True
    yield


def _seed_accounts() -> None:
    conn = api_db.get_connection()
    try:
        with conn:
            conn.execute(
                "INSERT INTO classes (class_id, name, teacher_id, created_at) "
                "VALUES ('cls-001', '一班', 'tea-001', ?)",
                (CREATED_AT,),
            )
            conn.execute(
                "INSERT INTO accounts "
                "(user_id, username, display_name, role, class_id, "
                "password_digest, session_epoch, created_at) "
                "VALUES ('stu-001', 'stu-001', 'stu-001', 'student', 'cls-001', 'x', 0, ?)",
                (CREATED_AT,),
            )
            conn.execute(
                "INSERT INTO accounts "
                "(user_id, username, display_name, role, class_id, "
                "password_digest, session_epoch, created_at) "
                "VALUES ('tea-001', 'tea-001', 'tea-001', 'teacher', 'cls-001', 'x', 0, ?)",
                (CREATED_AT,),
            )
    finally:
        conn.close()


def _create_gated_turn() -> str:
    response = create_turn(
        TurnCreateRequest(
            student_id="stu-001", topic="二次函数", require_plan_approval=True
        ),
        STUDENT,
        _Response(),
    )
    return response.turn_id


class _Response:
    headers: dict[str, str] = {}


def _apply_plan(turn_id: str, plan: dict | None = None) -> int:
    result = apply_event(
        turn_id,
        TurnEvent.PLAN_VALIDATED,
        plan if plan is not None else PLAN,
        expected_seq=1,
    )
    return result.seq


def _status(turn_id: str) -> str:
    conn = api_db.get_connection()
    try:
        row = conn.execute(
            "SELECT status FROM turns WHERE turn_id = ?", (turn_id,)
        ).fetchone()
        return str(row["status"])
    finally:
        conn.close()


def _step_count(turn_id: str) -> int:
    conn = api_db.get_connection()
    try:
        row = conn.execute(
            "SELECT COUNT(*) AS n FROM steps WHERE turn_id = ?", (turn_id,)
        ).fetchone()
        return int(row["n"])
    finally:
        conn.close()


def _plan_gate(turn_id: str) -> tuple[str, str | None]:
    conn = api_db.get_connection()
    try:
        row = conn.execute(
            "SELECT gate_id, submitted_at FROM gates "
            "WHERE turn_id = ? AND gate_kind = 'PLAN_APPROVAL'",
            (turn_id,),
        ).fetchone()
        assert row is not None
        return str(row["gate_id"]), row["submitted_at"]
    finally:
        conn.close()


def _insert_pending_version(turn_id: str, content: dict) -> None:
    conn = api_db.get_connection()
    try:
        with conn:
            conn.execute(
                "INSERT INTO plan_versions "
                "(version_id, turn_id, version, status, source, plan_content, "
                "content_state, reason, created_by, created_at, applied_at, "
                "superseded_by, rebased_from) "
                "VALUES (?, ?, 2, 'pending', 'direct', ?, 'complete', "
                "'teacher_edit', 'tea-001', ?, NULL, NULL, 1)",
                (f"ver-{turn_id}-2", turn_id, json.dumps(content), CREATED_AT),
            )
    finally:
        conn.close()


def _pointer(turn_id: str) -> int | None:
    conn = api_db.get_connection()
    try:
        row = conn.execute(
            "SELECT plan_version FROM turns WHERE turn_id = ?", (turn_id,)
        ).fetchone()
        return None if row["plan_version"] is None else int(row["plan_version"])
    finally:
        conn.close()


def test_gated_turn_waits_for_approval_then_materializes(db) -> None:
    _seed_accounts()
    turn_id = _create_gated_turn()
    assert _status(turn_id) == "DRAFT"

    seq = _apply_plan(turn_id)

    assert _status(turn_id) == "PENDING_GATE"
    assert _step_count(turn_id) == 0
    gate_id, submitted_at = _plan_gate(turn_id)
    assert submitted_at is None
    assert _pointer(turn_id) == 1

    result = approve_turn_plan(turn_id, TEACHER)

    assert result.turn_id == turn_id
    assert result.gate_id == gate_id
    assert result.plan_version == 1
    assert result.steps_created == 2
    assert _status(turn_id) == "READY"
    assert _step_count(turn_id) == 2
    assert _plan_gate(turn_id)[1] is not None
    assert seq >= 1


def test_default_turn_still_materializes_without_gate(db) -> None:
    response = create_turn(
        TurnCreateRequest(student_id="stu-001", topic="二次函数"),
        STUDENT,
        _Response(),
    )
    _apply_plan(response.turn_id, {k: v for k, v in PLAN.items() if k != "require_plan_approval"})

    assert _status(response.turn_id) == "READY"
    assert _step_count(response.turn_id) == 2


def test_approve_requires_pending_gate(db) -> None:
    _seed_accounts()
    response = create_turn(
        TurnCreateRequest(student_id="stu-001", topic="二次函数"),
        STUDENT,
        _Response(),
    )
    _apply_plan(response.turn_id, {k: v for k, v in PLAN.items() if k != "require_plan_approval"})

    with pytest.raises(ApiError) as exc_info:
        approve_turn_plan(response.turn_id, TEACHER)

    assert exc_info.value.status_code == 409
    assert exc_info.value.code == "GENERATION_STATE_NOT_ALLOWED"


def test_approve_applies_teacher_edited_complete_version(db) -> None:
    _seed_accounts()
    turn_id = _create_gated_turn()
    _apply_plan(turn_id)
    _insert_pending_version(turn_id, EDITED_PLAN)

    result = approve_turn_plan(turn_id, TEACHER)

    assert result.plan_version == 2
    assert result.steps_created == 1
    assert _pointer(turn_id) == 2
    assert _status(turn_id) == "READY"


def test_reject_keeps_pointer_and_approve_ignores_metadata_only(db) -> None:
    _seed_accounts()
    turn_id = _create_gated_turn()
    _apply_plan(turn_id)

    rejected = reject_turn_plan(
        turn_id, PlanRejectRequest(reason="节点顺序不合理"), STUDENT
    )
    assert rejected.plan_status == "pending"
    assert _pointer(turn_id) == 1

    result = approve_turn_plan(turn_id, TEACHER)

    assert result.plan_version == 1
    assert _step_count(turn_id) == 2
    conn = api_db.get_connection()
    try:
        pending = conn.execute(
            "SELECT status FROM plan_versions WHERE turn_id = ? AND version = 2",
            (turn_id,),
        ).fetchone()
        assert pending["status"] == "superseded"
    finally:
        conn.close()


def test_teacher_reject_returns_to_draft_and_voids_pending(db) -> None:
    _seed_accounts()
    turn_id = _create_gated_turn()
    _apply_plan(turn_id)
    reject_turn_plan(turn_id, PlanRejectRequest(reason="先复习再学"), STUDENT)

    rejected = reject_turn_plan(
        turn_id, PlanRejectRequest(reason="教师驳回：目标要重写"), TEACHER
    )

    assert rejected.plan_status == "rejected"
    assert rejected.next_action == "regenerate"
    assert _status(turn_id) == "DRAFT"
    assert _pointer(turn_id) == 1
    conn = api_db.get_connection()
    try:
        pending = conn.execute(
            "SELECT status FROM plan_versions WHERE turn_id = ? AND version = 2",
            (turn_id,),
        ).fetchone()
        assert pending["status"] == "superseded"
    finally:
        conn.close()


def test_teacher_can_edit_after_student_reject(db) -> None:
    _seed_accounts()
    turn_id = _create_gated_turn()
    _apply_plan(turn_id)
    reject_turn_plan(turn_id, PlanRejectRequest(reason="先复习再学"), STUDENT)

    edited = create_plan_version(
        turn_id,
        PlanVersionCreateRequest(
            mode="direct", plan=EDITED_PLAN, reason="按留言合并节点"
        ),
        TEACHER,
    )
    assert edited.version == 3
    assert edited.status == "pending"

    result = approve_turn_plan(turn_id, TEACHER)

    assert result.plan_version == 3
    assert result.steps_created == 1
    assert _step_count(turn_id) == 1


def test_second_approve_is_rejected(db) -> None:
    _seed_accounts()
    turn_id = _create_gated_turn()
    _apply_plan(turn_id)
    approve_turn_plan(turn_id, TEACHER)

    with pytest.raises(ApiError) as exc_info:
        approve_turn_plan(turn_id, TEACHER)

    assert exc_info.value.status_code == 409
