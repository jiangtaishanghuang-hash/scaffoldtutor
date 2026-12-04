"""F-A：未开始的回合，版本变更重建执行图；已开始的回合保持进度。

约束（见 docs/RESCUE-PLAN-2026-12-04.md §5.1）：
- 只有 READY 且所有 steps 都是 PENDING、事件流里没有 STEP_STARTED/STEP_COMPLETED；
- 任一步骤已开始则版本只落库（pending），steps 不动。
"""

from __future__ import annotations

import pytest

from api import db as api_db
from api.auth.models import Principal, Role
from api.routes.plan_versions import create_plan_version, rollback_plan_version
from api.routes.turns import create_turn
from api.schemas import (
    PlanVersionCreateRequest,
    PlanVersionRollbackRequest,
    TurnCreateRequest,
)
from scheduler import engine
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

BASE_PLAN = {
    "plan_id": "plan-1",
    "plan_version": 1,
    "nodes": [
        {"node_id": "n1", "node_ref": "kp-1", "title": "一步"},
        {"node_id": "n2", "node_ref": "kp-2", "title": "二步"},
    ],
    "dependencies": [{"from_node": "n1", "to_node": "n2"}],
}
MERGED_PLAN = {
    "plan_id": "plan-1",
    "nodes": [{"node_id": "n1", "node_ref": "kp-1", "title": "合并后的一步"}],
    "dependencies": [],
}


class _Response:
    headers: dict[str, str] = {}


@pytest.fixture()
def db(tmp_path, monkeypatch):
    monkeypatch.setenv("DB_PATH", str(tmp_path / "rebuild.db"))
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


def _new_turn() -> str:
    response = create_turn(
        TurnCreateRequest(student_id="stu-001", topic="二次函数"),
        STUDENT,
        _Response(),
    )
    return response.turn_id


def _apply_plan(turn_id: str) -> int:
    result = engine.apply_event(
        turn_id,
        TurnEvent.PLAN_VALIDATED,
        BASE_PLAN,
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


def _pointer(turn_id: str) -> int | None:
    conn = api_db.get_connection()
    try:
        row = conn.execute(
            "SELECT plan_version FROM turns WHERE turn_id = ?", (turn_id,)
        ).fetchone()
        return None if row["plan_version"] is None else int(row["plan_version"])
    finally:
        conn.close()


def _edit(turn_id: str):
    return create_plan_version(
        turn_id,
        PlanVersionCreateRequest(
            mode="direct", plan=MERGED_PLAN, reason="合并为一个节点"
        ),
        TEACHER,
    )


def test_ready_turn_rebuilds_steps_on_teacher_edit(db) -> None:
    _seed_accounts()
    turn_id = _new_turn()
    _apply_plan(turn_id)
    assert _status(turn_id) == "READY"
    assert _step_count(turn_id) == 2

    view = _edit(turn_id)

    assert view.status == "applied"
    assert _pointer(turn_id) == 2
    assert _step_count(turn_id) == 1
    assert _status(turn_id) == "READY"


def test_started_turn_keeps_steps(db) -> None:
    _seed_accounts()
    turn_id = _new_turn()
    seq = _apply_plan(turn_id)
    engine.apply_event(
        turn_id, TurnEvent.STEP_STARTED, {"order_no": 1}, expected_seq=seq
    )
    assert _status(turn_id) == "RUNNING"
    assert _step_count(turn_id) == 2

    view = _edit(turn_id)

    assert view.status == "pending"
    assert _pointer(turn_id) == 1
    assert _step_count(turn_id) == 2
    assert _status(turn_id) == "RUNNING"


def test_rollback_rebuilds_steps_when_not_started(db) -> None:
    _seed_accounts()
    turn_id = _new_turn()
    _apply_plan(turn_id)
    _edit(turn_id)
    assert _pointer(turn_id) == 2
    assert _step_count(turn_id) == 1

    view = rollback_plan_version(
        turn_id,
        1,
        PlanVersionRollbackRequest(reason="回到两节点"),
        TEACHER,
    )

    assert view.status == "applied"
    assert _pointer(turn_id) == 3
    assert _step_count(turn_id) == 2
