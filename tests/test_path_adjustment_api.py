"""P3：路径调整（建议 + 教师批准）。

直接调用路由函数（不经过 HTTP），验证：
- 建议由摘要纯函数算出：已掌握且先修到位 → skip；正在学 → continue；未开始 → normal；
  证据不足 → assess；有失败/提示 → review；
- 建议本身不生效：只有教师批准才写 PATH_ADJUSTED 事件，回合状态不变；
- 同一调整只能被处理一次；越权与不存在同码 404。
"""

from __future__ import annotations

import json

import pytest

from api import db as api_db
from api.auth.models import Principal, Role
from api.errors import ApiError
from api.routes.path_adjustments import list_adjustments, propose_adjustment
from pathplan import service as path_service
from pathplan.errors import PathError
from plan_version.bootstrap import bootstrap_initial_version
from plan_version.errors import PlanVersionError, PlanVersionErrorCode
from plan_version.service import get_current_plan

CREATED_AT = "2026-01-01T00:00:00+00:00"
TURN_ID = "turn-p3"

TEACHER = Principal(
    user_id="t-001",
    username="t-001",
    display_name="t-001",
    role=Role.TEACHER,
    class_id=None,
    class_name=None,
)

OTHER_TEACHER = Principal(
    user_id="t-999",
    username="t-999",
    display_name="t-999",
    role=Role.TEACHER,
    class_id=None,
    class_name=None,
)

STUDENT = Principal(
    user_id="stu-001",
    username="stu-001",
    display_name="stu-001",
    role=Role.STUDENT,
    class_id="cls-001",
    class_name="一班",
)

PLAN_PAYLOAD = {
    "plan_id": "plan-p3",
    "plan_version": 1,
    "nodes": [
        {"node_id": "n1", "node_ref": "kp-2.1", "title": "二次函数基础与图像"},
        {"node_id": "n2", "node_ref": "kp-2.2", "title": "顶点、对称轴与最值"},
        {"node_id": "n3", "node_ref": "kp-2.3", "title": "二次函数应用题"},
    ],
    "dependencies": [
        {"from_node": "n1", "to_node": "n2"},
        {"from_node": "n2", "to_node": "n3"},
    ],
}


@pytest.fixture()
def db(tmp_path, monkeypatch):
    monkeypatch.setenv("DB_PATH", str(tmp_path / "path.db"))
    assert api_db.init_db() is True
    yield


def _seed(
    *,
    steps: tuple[tuple[str, str], ...] = (
        ("kp-2.1", "DONE"),
        ("kp-2.2", "RUNNING"),
        ("kp-2.3", "PENDING"),
    ),
    turn_status: str = "RUNNING",
) -> None:
    conn = api_db.get_connection()
    try:
        with conn:
            conn.execute(
                "INSERT INTO classes (class_id, name, teacher_id, created_at) "
                "VALUES (?, ?, ?, ?)",
                ("cls-001", "一班", "t-001", CREATED_AT),
            )
            for user_id, role, username in (
                ("stu-001", "student", "stu001"),
                ("t-001", "teacher", "t001"),
            ):
                conn.execute(
                    "INSERT INTO accounts "
                    "(user_id, username, password_digest, role, class_id, display_name, created_at) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?)",
                    (user_id, username, "x" * 64, role, "cls-001", user_id, CREATED_AT),
                )
            conn.execute(
                "INSERT INTO turns "
                "(turn_id, student_id, topic, status, seq, created_at, updated_at) "
                "VALUES (?, ?, ?, ?, 1, ?, ?)",
                (TURN_ID, "stu-001", "二次函数", turn_status, CREATED_AT, CREATED_AT),
            )
            conn.execute(
                "INSERT INTO events (event_id, turn_id, type, payload, seq, created_at) "
                "VALUES (?, ?, 'PLAN_VALIDATED', ?, 1, ?)",
                ("ev-plan", TURN_ID, json.dumps(PLAN_PAYLOAD, ensure_ascii=False), CREATED_AT),
            )
            bootstrap_initial_version(conn, TURN_ID, PLAN_PAYLOAD)
            conn.execute("DELETE FROM steps WHERE turn_id = ?", (TURN_ID,))
            for index, (node_ref, status) in enumerate(steps, start=1):
                conn.execute(
                    "INSERT INTO steps (step_id, turn_id, node_ref, status, order_no, created_at) "
                    "VALUES (?, ?, ?, ?, ?, ?)",
                    (f"st-{index}", TURN_ID, node_ref, status, index, CREATED_AT),
                )
    finally:
        conn.close()


def _append_event(seq: int, event_type: str, payload: dict[str, object]) -> None:
    conn = api_db.get_connection()
    try:
        with conn:
            latest = conn.execute(
                "SELECT COALESCE(MAX(seq), 0) FROM events WHERE turn_id = ?",
                (TURN_ID,),
            ).fetchone()[0]
            actual_seq = max(seq, int(latest) + 1)
            conn.execute(
                "INSERT INTO events (event_id, turn_id, type, payload, seq, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (
                    f"ev-{seq}",
                    TURN_ID,
                    event_type,
                    json.dumps(payload),
                    actual_seq,
                    CREATED_AT,
                ),
            )
            conn.execute(
                "UPDATE turns SET seq = ? WHERE turn_id = ?",
                (actual_seq, TURN_ID),
            )
    finally:
        conn.close()


def test_proposal_actions_follow_summary(db):
    _seed()
    view = propose_adjustment(TURN_ID, principal=TEACHER)
    assert view.state == "proposed"
    assert view.version == 1
    actions = {item.node_ref: item.action for item in view.actions}
    assert actions == {
        "kp-2.1": "checkpoint",
        "kp-2.2": "continue",
        "kp-2.3": "normal",
    }


def test_review_and_assess_actions(db):
    _seed(steps=(("kp-2.1", "RUNNING"),))
    for index in range(3):
        _append_event(10 + index, "HINT_SHOWN", {"level": 1, "node_ref": "kp-2.1"})
    view = propose_adjustment(TURN_ID, principal=TEACHER)
    actions = {item.node_ref: item.action for item in view.actions}
    assert actions["kp-2.1"] == "review"
    # 计划里有、但没有任何证据的节点：先取证，不猜。
    assert actions["kp-2.2"] == "assess"
    assert actions["kp-2.3"] == "assess"


def test_mastered_without_prerequisites_is_normal(db):
    # 只完成 kp-2.2（先修 kp-2.1 没完成）→ 不能跳过，按顺序学。
    _seed(steps=(("kp-2.1", "PENDING"), ("kp-2.2", "DONE")))
    view = propose_adjustment(TURN_ID, principal=TEACHER)
    actions = {item.node_ref: item.action for item in view.actions}
    assert actions["kp-2.2"] == "normal"


def test_approve_writes_event_and_keeps_status(db):
    _seed()
    view = propose_adjustment(TURN_ID, principal=TEACHER)
    conn = api_db.get_connection()
    try:
        conn.execute("BEGIN IMMEDIATE")
        decided = path_service.decide(
            conn, adjustment_id=view.adjustment_id, teacher_id="t-001", approve=True
        )
        conn.commit()
        status = conn.execute(
            "SELECT status FROM turns WHERE turn_id = ?", (TURN_ID,)
        ).fetchone()["status"]
        event = conn.execute(
            "SELECT type, payload FROM events WHERE turn_id = ? ORDER BY seq DESC LIMIT 1",
            (TURN_ID,),
        ).fetchone()
    finally:
        conn.close()

    assert decided.state == "approved"
    assert decided.decided_at is not None
    assert status == "RUNNING"  # 调整路径不推进回合
    assert event["type"] == "PATH_ADJUSTED"
    payload = json.loads(event["payload"])
    assert payload["adjustment_id"] == view.adjustment_id
    assert payload["node_count"] == 3


def test_reject_does_not_write_event_and_cannot_redecide(db):
    _seed()
    view = propose_adjustment(TURN_ID, principal=TEACHER)
    conn = api_db.get_connection()
    try:
        conn.execute("BEGIN IMMEDIATE")
        decided = path_service.decide(
            conn,
            adjustment_id=view.adjustment_id,
            teacher_id="t-001",
            approve=False,
            note="先补基础",
        )
        conn.commit()
        events = conn.execute(
            "SELECT COUNT(*) AS n FROM events WHERE turn_id = ? AND type = 'PATH_ADJUSTED'",
            (TURN_ID,),
        ).fetchone()["n"]
    finally:
        conn.close()

    assert decided.state == "rejected"
    assert decided.note == "先补基础"
    assert events == 0

    conn = api_db.get_connection()
    try:
        with pytest.raises(PathError) as second:
            path_service.decide(
                conn, adjustment_id=view.adjustment_id, teacher_id="t-001", approve=True
            )
    finally:
        conn.close()
    assert second.value.status_code == 409


def test_other_teacher_cannot_propose_or_decide(db):
    _seed()
    with pytest.raises(PathError) as propose_error:
        path_service.propose(api_db.get_connection(), turn_id=TURN_ID, teacher_id="t-999")
    assert propose_error.value.status_code == 404

    view = propose_adjustment(TURN_ID, principal=TEACHER)
    conn = api_db.get_connection()
    try:
        with pytest.raises(PathError) as decide_error:
            path_service.decide(
                conn, adjustment_id=view.adjustment_id, teacher_id="t-999", approve=True
            )
    finally:
        conn.close()
    assert decide_error.value.status_code == 404


def test_student_sees_own_adjustments_only(db):
    _seed()
    proposed = propose_adjustment(TURN_ID, principal=TEACHER)
    # 学生不应在教师决策前看到草案；审批后才看到生效记录。
    assert list_adjustments(TURN_ID, principal=STUDENT).total == 0
    conn = api_db.get_connection()
    try:
        conn.execute("BEGIN IMMEDIATE")
        path_service.decide(
            conn,
            adjustment_id=proposed.adjustment_id,
            teacher_id=TEACHER.user_id,
            approve=True,
        )
        conn.commit()
    finally:
        conn.close()

    listed = list_adjustments(TURN_ID, principal=STUDENT)
    assert listed.total == 1
    assert listed.items[0].state == "approved"

    other = Principal(
        user_id="stu-999",
        username="stu-999",
        display_name="stu-999",
        role=Role.STUDENT,
        class_id="cls-001",
        class_name="一班",
    )
    with pytest.raises(ApiError) as error:
        list_adjustments(TURN_ID, principal=other)
    assert error.value.status_code == 404


def test_approved_review_path_rebuilds_unstarted_ready_execution_graph(db):
    _seed(
        turn_status="READY",
        steps=(
            ("kp-2.1", "PENDING"),
            ("kp-2.2", "PENDING"),
            ("kp-2.3", "PENDING"),
        ),
    )
    for seq in (2, 3, 4):
        _append_event(seq, "HINT_SHOWN", {"level": 1, "node_ref": "kp-2.2"})

    proposed = propose_adjustment(TURN_ID, principal=TEACHER)
    assert {item.node_ref: item.action for item in proposed.actions}["kp-2.2"] == "review"

    conn = api_db.get_connection()
    try:
        conn.execute("BEGIN IMMEDIATE")
        path_service.decide(
            conn,
            adjustment_id=proposed.adjustment_id,
            teacher_id=TEACHER.user_id,
            approve=True,
            note="按卡点增加复习",
        )
        conn.commit()
        current = conn.execute(
            "SELECT plan_version, status FROM turns WHERE turn_id = ?", (TURN_ID,)
        ).fetchone()
        current_plan = get_current_plan(conn, TURN_ID)
        steps_after = conn.execute(
            "SELECT node_ref, order_no, status FROM steps WHERE turn_id = ? "
            "ORDER BY order_no",
            (TURN_ID,),
        ).fetchall()
    finally:
        conn.close()

    assert current["plan_version"] == 2
    assert current["status"] == "READY"
    assert [node["title"] for node in current_plan["plan"]["nodes"]] == [
        "二次函数基础与图像",
        "复习：顶点、对称轴与最值",
        "顶点、对称轴与最值",
        "二次函数应用题",
    ]
    assert len(steps_after) == 4
    assert {row["status"] for row in steps_after} == {"PENDING"}


def test_approved_path_does_not_rebuild_started_running_execution_graph(db):
    _seed()
    proposed = propose_adjustment(TURN_ID, principal=TEACHER)
    conn = api_db.get_connection()
    try:
        before = [
            tuple(row)
            for row in conn.execute(
                "SELECT step_id, node_ref, status, order_no FROM steps "
                "WHERE turn_id = ? ORDER BY order_no",
                (TURN_ID,),
            ).fetchall()
        ]
        conn.execute("BEGIN IMMEDIATE")
        path_service.decide(
            conn,
            adjustment_id=proposed.adjustment_id,
            teacher_id=TEACHER.user_id,
            approve=True,
        )
        conn.commit()
        after = [
            tuple(row)
            for row in conn.execute(
                "SELECT step_id, node_ref, status, order_no FROM steps "
                "WHERE turn_id = ? ORDER BY order_no",
                (TURN_ID,),
            ).fetchall()
        ]
        status = conn.execute(
            "SELECT status FROM turns WHERE turn_id = ?", (TURN_ID,)
        ).fetchone()["status"]
    finally:
        conn.close()

    assert after == before
    assert status == "RUNNING"


def test_approve_maps_plan_version_conflict_to_path_error(db, monkeypatch):
    _seed()
    conn = api_db.get_connection()
    try:
        proposed = path_service.propose(conn, turn_id=TURN_ID, teacher_id=TEACHER.user_id)
        conn.commit()

        def conflict(*args, **kwargs):
            raise PlanVersionError(PlanVersionErrorCode.PLAN_VERSION_CONFLICT)

        monkeypatch.setattr(path_service.plan_version_service, "create_version", conflict)
        with pytest.raises(PathError) as exc:
            path_service.decide(
                conn,
                adjustment_id=proposed.adjustment_id,
                teacher_id=TEACHER.user_id,
                approve=True,
            )
        assert exc.value.status_code == 409
        stored = path_service.store.get_adjustment(conn, proposed.adjustment_id)
        assert stored is not None and stored.state == "proposed"
    finally:
        conn.close()


def test_path_proposal_freezes_student_preference_snapshot(db):
    from api.preferences_service import update_preferences

    _seed()
    conn = api_db.get_connection()
    try:
        with conn:
            update_preferences(
                conn,
                user_id="stu-001",
                explanation_style="examples_first",
                session_minutes=30,
                learning_goal="",
            )
        proposed = path_service.propose(conn, turn_id=TURN_ID, teacher_id=TEACHER.user_id)
        assert proposed.preference_snapshot == {
            "explanation_style": "examples_first",
            "session_minutes": 30,
        }
        with conn:
            update_preferences(
                conn,
                user_id="stu-001",
                explanation_style="concise",
                session_minutes=45,
                learning_goal="",
            )
        stored = path_service.store.get_adjustment(conn, proposed.adjustment_id)
        assert stored.preference_snapshot == proposed.preference_snapshot
    finally:
        conn.close()


def test_path_proposal_pins_latest_node_submission_and_never_invents_one(db):
    _seed()
    conn = api_db.get_connection()
    try:
        without_submission = path_service.propose(
            conn, turn_id=TURN_ID, teacher_id=TEACHER.user_id
        )
        assert all("submission pin" not in item.reason for item in without_submission.actions)

        with conn:
            conn.execute(
                "INSERT INTO submissions "
                "(submission_id, turn_id, student_id, node_ref, content, "
                "content_sha256, char_count, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    "sub-path-pin",
                    TURN_ID,
                    "stu-001",
                    "kp-2.2",
                    "student work",
                    "a" * 64,
                    12,
                    CREATED_AT,
                ),
            )
        first = path_service.propose(conn, turn_id=TURN_ID, teacher_id=TEACHER.user_id)
        second = path_service.propose(conn, turn_id=TURN_ID, teacher_id=TEACHER.user_id)
        action_first = next(item for item in first.actions if item.node_ref == "kp-2.2")
        action_second = next(item for item in second.actions if item.node_ref == "kp-2.2")
        assert action_first.reason.endswith("submission pin sub-path-pin")
        assert action_second.reason == action_first.reason
        unrelated = next(item for item in first.actions if item.node_ref == "kp-2.1")
        assert "submission pin" not in unrelated.reason
    finally:
        conn.close()


def test_mastered_node_with_ready_prerequisites_proposes_checkpoint(db):
    _seed(steps=(("kp-2.1", "DONE"),), turn_status="READY")
    conn = api_db.get_connection()
    try:
        proposed = path_service.propose(conn, turn_id=TURN_ID, teacher_id=TEACHER.user_id)
        mastered = next(item for item in proposed.actions if item.node_ref == "kp-2.1")
        assert mastered.action == "checkpoint"
        assert "skip" not in mastered.reason
    finally:
        conn.close()
