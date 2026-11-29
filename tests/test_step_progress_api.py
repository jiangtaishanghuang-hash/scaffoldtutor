"""S1：执行图推进端点（start / complete）。

数据库直插一个 READY 回合 + 3 个 PENDING 步骤，然后直接调用路由函数，
验证状态机拒绝、双盲 404 与"完成后自动开下一步"的语义。
"""

from __future__ import annotations

import pytest

from api import db as api_db
from api.auth.models import Principal, Role
from api.errors import ApiError
from api.routes.turns import complete_turn_step, start_turn_step

CREATED_AT = "2026-01-01T00:00:00+00:00"
TURN_ID = "turn-s1"

STUDENT = Principal(
    user_id="stu-001",
    username="stu-001",
    display_name="stu-001",
    role=Role.STUDENT,
    class_id="cls-001",
    class_name="一班",
)

OTHER_STUDENT = Principal(
    user_id="stu-999",
    username="stu-999",
    display_name="stu-999",
    role=Role.STUDENT,
    class_id="cls-001",
    class_name="一班",
)


@pytest.fixture()
def db(tmp_path, monkeypatch):
    monkeypatch.setenv("DB_PATH", str(tmp_path / "steps.db"))
    assert api_db.init_db() is True
    yield


def _seed_turn(*, status: str = "READY", seq: int = 1, steps: int = 3) -> None:
    conn = api_db.get_connection()
    try:
        with conn:
            conn.execute(
                "INSERT INTO turns "
                "(turn_id, student_id, topic, status, seq, created_at, updated_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?)",
                (TURN_ID, "stu-001", "二次函数", status, seq, CREATED_AT, CREATED_AT),
            )
            for order_no in range(1, steps + 1):
                conn.execute(
                    "INSERT INTO steps "
                    "(step_id, turn_id, node_ref, status, order_no, created_at) "
                    "VALUES (?, ?, ?, 'PENDING', ?, ?)",
                    (f"step-{order_no}", TURN_ID, f"kp-{order_no}", order_no, CREATED_AT),
                )
    finally:
        conn.close()


def _step_status(order_no: int) -> str:
    conn = api_db.get_connection()
    try:
        row = conn.execute(
            "SELECT status FROM steps WHERE turn_id = ? AND order_no = ?",
            (TURN_ID, order_no),
        ).fetchone()
    finally:
        conn.close()
    assert row is not None
    return str(row["status"])


def _turn_row() -> dict[str, object]:
    conn = api_db.get_connection()
    try:
        row = conn.execute(
            "SELECT status, seq FROM turns WHERE turn_id = ?", (TURN_ID,)
        ).fetchone()
    finally:
        conn.close()
    assert row is not None
    return {"status": str(row["status"]), "seq": int(row["seq"])}


def _events() -> list[tuple[str, int]]:
    conn = api_db.get_connection()
    try:
        rows = conn.execute(
            "SELECT type, seq FROM events WHERE turn_id = ? ORDER BY seq ASC",
            (TURN_ID,),
        ).fetchall()
    finally:
        conn.close()
    return [(str(row["type"]), int(row["seq"])) for row in rows]


def _error(exc_info: pytest.ExceptionInfo[ApiError]) -> tuple[int, str]:
    error = exc_info.value
    return error.status_code, error.code


def test_start_first_step_moves_turn_to_running(db):
    _seed_turn()
    progress = start_turn_step(TURN_ID, 1, STUDENT)

    assert progress.turn_id == TURN_ID
    assert progress.order_no == 1
    assert progress.step_status == "RUNNING"
    assert progress.turn_status.value == "RUNNING"
    assert progress.seq == 2
    assert progress.has_next is True
    assert progress.next_order_no == 2
    assert _step_status(1) == "RUNNING"
    assert _events() == [("STEP_STARTED", 2)]


def test_start_twice_is_rejected_with_step_not_pending(db):
    _seed_turn()
    start_turn_step(TURN_ID, 1, STUDENT)

    with pytest.raises(ApiError) as exc_info:
        start_turn_step(TURN_ID, 1, STUDENT)
    assert _error(exc_info) == (409, "STEP_NOT_PENDING")


def test_complete_auto_starts_the_next_step(db):
    _seed_turn()
    start_turn_step(TURN_ID, 1, STUDENT)

    progress = complete_turn_step(TURN_ID, 1, STUDENT)

    assert progress.step_status == "DONE"
    assert progress.turn_status.value == "RUNNING"
    assert progress.has_next is True
    assert progress.next_order_no == 2
    assert _step_status(1) == "DONE"
    # 状态机在"完成且还有下一步"时自动把下一步置为 RUNNING。
    assert _step_status(2) == "RUNNING"
    assert [event for event, _ in _events()] == ["STEP_STARTED", "STEP_COMPLETED"]


def test_complete_last_step_finishes_the_turn(db):
    _seed_turn()
    start_turn_step(TURN_ID, 1, STUDENT)
    complete_turn_step(TURN_ID, 1, STUDENT)
    complete_turn_step(TURN_ID, 2, STUDENT)

    progress = complete_turn_step(TURN_ID, 3, STUDENT)

    assert progress.step_status == "DONE"
    assert progress.turn_status.value == "DONE"
    assert progress.has_next is False
    assert progress.next_order_no is None
    assert _turn_row()["status"] == "DONE"


def test_complete_pending_step_is_rejected(db):
    _seed_turn()
    start_turn_step(TURN_ID, 1, STUDENT)

    with pytest.raises(ApiError) as exc_info:
        complete_turn_step(TURN_ID, 3, STUDENT)
    assert _error(exc_info) == (409, "STEP_NOT_RUNNING")


def test_unknown_step_returns_404(db):
    _seed_turn()

    with pytest.raises(ApiError) as exc_info:
        start_turn_step(TURN_ID, 99, STUDENT)
    assert _error(exc_info) == (404, "STEP_NOT_FOUND")


def test_other_student_gets_double_blind_404(db):
    _seed_turn()

    with pytest.raises(ApiError) as exc_info:
        start_turn_step(TURN_ID, 1, OTHER_STUDENT)
    assert _error(exc_info) == (404, "TURN_NOT_FOUND")


def test_start_after_turn_done_is_rejected(db):
    _seed_turn(steps=1)
    start_turn_step(TURN_ID, 1, STUDENT)
    complete_turn_step(TURN_ID, 1, STUDENT)

    with pytest.raises(ApiError) as exc_info:
        start_turn_step(TURN_ID, 1, STUDENT)
    # 步骤已 DONE → 先被路由层的状态前置拦下（不是状态机 409）。
    assert _error(exc_info)[0] == 409
