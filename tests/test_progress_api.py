"""P2：学习者状态摘要。

直接调用路由函数（不经过 HTTP），验证：
- 判定优先级固定，且每条结论都能追溯到 sources；
- 同一份数据重算两次完全一致（摘要不落表、不依赖当前时间）；
- 计划里有、但没有任何证据的节点显示 insufficient；
- 越权与不存在同码 404，教师只能看本班。
"""

from __future__ import annotations

import json

import pytest

from api import db as api_db
from api.auth.models import Principal, Role
from api.errors import ApiError
from api.routes.progress import get_progress

CREATED_AT = "2026-01-01T00:00:00+00:00"
LATER = "2026-01-02T00:00:00+00:00"
TURN_ID = "turn-p2"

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

PLAN_PAYLOAD = {
    "plan_id": "plan-p2",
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
    monkeypatch.setenv("DB_PATH", str(tmp_path / "progress.db"))
    assert api_db.init_db() is True
    yield


def _seed(*, status: str = "RUNNING") -> None:
    conn = api_db.get_connection()
    try:
        with conn:
            conn.execute(
                "INSERT INTO classes (class_id, name, teacher_id, created_at) "
                "VALUES (?, ?, ?, ?)",
                ("cls-001", "一班", "t-001", CREATED_AT),
            )
            conn.execute(
                "INSERT INTO accounts "
                "(user_id, username, password_digest, role, class_id, display_name, created_at) "
                "VALUES (?, ?, ?, 'student', ?, ?, ?)",
                ("stu-001", "stu001", "x" * 64, "cls-001", "学生一", CREATED_AT),
            )
            conn.execute(
                "INSERT INTO accounts "
                "(user_id, username, password_digest, role, class_id, display_name, created_at) "
                "VALUES (?, ?, ?, 'teacher', ?, ?, ?)",
                ("t-001", "t001", "x" * 64, "cls-001", "教师一", CREATED_AT),
            )
            conn.execute(
                "INSERT INTO turns "
                "(turn_id, student_id, topic, status, seq, created_at, updated_at) "
                "VALUES (?, ?, ?, ?, 1, ?, ?)",
                (TURN_ID, "stu-001", "二次函数", status, CREATED_AT, CREATED_AT),
            )
            conn.execute(
                "INSERT INTO events (event_id, turn_id, type, payload, seq, created_at) "
                "VALUES (?, ?, 'PLAN_VALIDATED', ?, 1, ?)",
                ("ev-plan", TURN_ID, json.dumps(PLAN_PAYLOAD, ensure_ascii=False), CREATED_AT),
            )
            conn.execute(
                "INSERT INTO steps (step_id, turn_id, node_ref, status, order_no, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                ("st-1", TURN_ID, "kp-2.1", "DONE", 1, CREATED_AT),
            )
            conn.execute(
                "INSERT INTO steps (step_id, turn_id, node_ref, status, order_no, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                ("st-2", TURN_ID, "kp-2.2", "RUNNING", 2, CREATED_AT),
            )
            conn.execute(
                "INSERT INTO steps (step_id, turn_id, node_ref, status, order_no, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                ("st-3", TURN_ID, "kp-2.3", "PENDING", 3, CREATED_AT),
            )
    finally:
        conn.close()


def _append_event(seq: int, event_type: str, payload: dict[str, object]) -> None:
    conn = api_db.get_connection()
    try:
        with conn:
            conn.execute(
                "INSERT INTO events (event_id, turn_id, type, payload, seq, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (f"ev-{seq}", TURN_ID, event_type, json.dumps(payload), seq, LATER),
            )
    finally:
        conn.close()


def test_levels_follow_fixed_precedence(db):
    _seed()
    for index in range(3):
        _append_event(10 + index, "HINT_SHOWN", {"level": 1, "order_no": 2})
    _append_event(20, "STEP_FAILED", {"node_ref": "kp-2.3", "reason_code": "judge_failed"})
    _append_event(21, "STEP_FAILED", {"node_ref": "kp-2.3", "reason_code": "judge_failed"})

    response = get_progress(TURN_ID, principal=STUDENT)
    by_ref = {node.node_ref: node for node in response.nodes}
    assert [node.node_ref for node in response.nodes] == ["kp-2.1", "kp-2.2", "kp-2.3"]
    assert by_ref["kp-2.1"].level == "mastered"
    assert by_ref["kp-2.2"].level == "needs_review"  # 提示 3 次触发降级
    assert by_ref["kp-2.3"].level == "needs_review"  # 失败 2 次触发降级
    assert by_ref["kp-2.1"].title == "二次函数基础与图像"
    assert "step:done" in by_ref["kp-2.1"].sources
    assert by_ref["kp-2.2"].hint_count == 3
    assert "hint:3" in by_ref["kp-2.2"].sources
    assert by_ref["kp-2.3"].failed_count == 2
    assert by_ref["kp-2.2"].evidence_count >= 3


def test_recompute_is_stable(db):
    _seed()
    _append_event(10, "HINT_SHOWN", {"level": 2, "node_ref": "kp-2.2"})
    first = get_progress(TURN_ID, principal=STUDENT)
    second = get_progress(TURN_ID, principal=STUDENT)
    assert first == second


def test_plan_node_without_evidence_is_insufficient(db):
    _seed()
    conn = api_db.get_connection()
    try:
        with conn:
            conn.execute(
                "INSERT INTO events (event_id, turn_id, type, payload, seq, created_at) "
                "VALUES (?, ?, 'PLAN_VALIDATED', ?, 2, ?)",
                (
                    "ev-plan-2",
                    TURN_ID,
                    json.dumps(
                        {
                            "plan_id": "plan-p2b",
                            "plan_version": 2,
                            "nodes": [
                                {"node_id": "n1", "node_ref": "kp-2.1", "title": "基础"},
                                {"node_id": "n9", "node_ref": "kp-2.9", "title": "三角恒等"},
                            ],
                            "dependencies": [],
                        },
                        ensure_ascii=False,
                    ),
                    LATER,
                ),
            )
    finally:
        conn.close()

    response = get_progress(TURN_ID, principal=STUDENT)
    by_ref = {node.node_ref: node for node in response.nodes}
    assert by_ref["kp-2.9"].level == "insufficient"
    assert by_ref["kp-2.9"].evidence_count == 0
    assert by_ref["kp-2.9"].sources == []


def test_access_is_scoped_like_other_turn_endpoints(db):
    _seed()

    with pytest.raises(ApiError) as other_student:
        get_progress(TURN_ID, principal=OTHER_STUDENT)
    assert other_student.value.status_code == 404
    assert str(other_student.value.code) == "TURN_NOT_FOUND"

    with pytest.raises(ApiError) as other_teacher:
        get_progress(TURN_ID, principal=OTHER_TEACHER)
    assert other_teacher.value.status_code == 404

    # 本班教师可以看，且结论与学生看到的一致。
    teacher_view = get_progress(TURN_ID, principal=TEACHER)
    student_view = get_progress(TURN_ID, principal=STUDENT)
    assert teacher_view == student_view


def test_mastered_requires_both_sources(db):
    _seed()
    conn = api_db.get_connection()
    try:
        with conn:
            conn.execute(
                "INSERT INTO assessments "
                "(assessment_id, turn_id, student_id, node_ref, level, correct_count, "
                " total_count, answers, created_at) "
                "VALUES (?, ?, ?, ?, 'mastered', 2, 2, ?, ?)",
                ("as-1", TURN_ID, "stu-001", "kp-2.1", "{}", LATER),
            )
    finally:
        conn.close()

    node = next(
        item for item in get_progress(TURN_ID, principal=STUDENT).nodes if item.node_ref == "kp-2.1"
    )
    assert node.level == "mastered"
    assert node.assessment_level == "mastered"
    assert set(node.sources) == {"assessment:mastered", "step:done"}


def test_duplicate_node_ref_pending_after_done_is_not_mastered(db):
    _seed()
    conn = api_db.get_connection()
    try:
        with conn:
            conn.execute(
                "INSERT INTO steps (step_id, turn_id, node_ref, status, order_no, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                ("st-1b", TURN_ID, "kp-2.1", "PENDING", 4, CREATED_AT),
            )
    finally:
        conn.close()

    response = get_progress(TURN_ID, principal=STUDENT)
    node = next(item for item in response.nodes if item.node_ref == "kp-2.1")
    assert node.step_status == "PENDING"
    assert node.level != "mastered"
