"""P4：知识地图投影。

直接调用路由函数，验证：
- 节点按课程顺序、层号由最长先修链算（kp-2.1 → 0，kp-2.2 → 1，kp-2.3 → 2）；
- 边与 `curriculum/path_rules.yaml` 的先修关系一致，先修里课程外的节点只留边不造节点；
- 状态来自状态摘要（同一份证据两次结果完全相同）；
- 越权与不存在同码 404，教师看本班。
"""

from __future__ import annotations

import json

import pytest

from api import db as api_db
from api.auth.models import Principal, Role
from api.errors import ApiError
from api.routes.knowledge_map import get_knowledge_map

CREATED_AT = "2026-01-01T00:00:00+00:00"
TURN_ID = "turn-p4"

TEACHER = Principal(
    user_id="t-001",
    username="t-001",
    display_name="t-001",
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

OTHER_STUDENT = Principal(
    user_id="stu-002",
    username="stu-002",
    display_name="stu-002",
    role=Role.STUDENT,
    class_id="cls-001",
    class_name="一班",
)

PLAN_PAYLOAD = {
    "plan_id": "plan-p4",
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
    monkeypatch.setenv("DB_PATH", str(tmp_path / "map.db"))
    assert api_db.init_db() is True
    yield


def _seed(
    *,
    steps: tuple[tuple[str, str], ...] = (
        ("kp-2.1", "DONE"),
        ("kp-2.2", "RUNNING"),
        ("kp-2.3", "PENDING"),
    ),
    with_plan: bool = True,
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
                ("stu-002", "student", "stu002"),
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
                "VALUES (?, ?, ?, 'RUNNING', 1, ?, ?)",
                (TURN_ID, "stu-001", "二次函数", CREATED_AT, CREATED_AT),
            )
            if with_plan:
                conn.execute(
                    "INSERT INTO events (event_id, turn_id, type, payload, seq, created_at) "
                    "VALUES (?, ?, 'PLAN_VALIDATED', ?, 1, ?)",
                    (
                        "ev-plan",
                        TURN_ID,
                        json.dumps(PLAN_PAYLOAD, ensure_ascii=False),
                        CREATED_AT,
                    ),
                )
            for index, (node_ref, status) in enumerate(steps, start=1):
                conn.execute(
                    "INSERT INTO steps (step_id, turn_id, node_ref, status, order_no, created_at) "
                    "VALUES (?, ?, ?, ?, ?, ?)",
                    (f"st-{index}", TURN_ID, node_ref, status, index, CREATED_AT),
                )
    finally:
        conn.close()


def test_map_lists_course_nodes_in_order_with_depth(db):
    _seed()
    view = get_knowledge_map(TURN_ID, principal=STUDENT)
    assert view.course_id == "course-quadratic"
    refs = [node.node_ref for node in view.nodes]
    assert refs == ["kp-2.1", "kp-2.2", "kp-2.3"]
    depths = {node.node_ref: node.depth for node in view.nodes}
    assert depths == {"kp-2.1": 0, "kp-2.2": 1, "kp-2.3": 2}
    assert view.total == 3


def test_map_edges_follow_prerequisites(db):
    _seed()
    view = get_knowledge_map(TURN_ID, principal=STUDENT)
    edges = {(edge.from_node, edge.to_node) for edge in view.edges}
    assert edges == {("kp-2.1", "kp-2.2"), ("kp-2.2", "kp-2.3")}
    parents = {node.node_ref: node.prerequisites for node in view.nodes}
    assert parents["kp-2.1"] == []
    assert parents["kp-2.2"] == ["kp-2.1"]


def test_map_levels_come_from_progress_summary(db):
    _seed()
    view = get_knowledge_map(TURN_ID, principal=STUDENT)
    levels = {node.node_ref: node.level for node in view.nodes}
    assert levels["kp-2.1"] == "mastered"  # 步骤已完成
    assert levels["kp-2.2"] == "in_progress"  # RUNNING
    assert levels["kp-2.3"] == "not_started"  # 未开始

    conn = api_db.get_connection()
    try:
        with conn:
            for index in range(3):
                conn.execute(
                    "INSERT INTO events (event_id, turn_id, type, payload, seq, created_at) "
                    "VALUES (?, ?, 'HINT_SHOWN', ?, ?, ?)",
                    (
                        f"ev-hint-{index}",
                        TURN_ID,
                        json.dumps({"level": 1, "node_ref": "kp-2.1"}),
                        10 + index,
                        CREATED_AT,
                    ),
                )
    finally:
        conn.close()

    view = get_knowledge_map(TURN_ID, principal=STUDENT)
    levels = {node.node_ref: node.level for node in view.nodes}
    assert levels["kp-2.1"] == "needs_review"  # 提示超过阈值，地图跟着摘要变


def test_map_is_deterministic(db):
    _seed()
    first = get_knowledge_map(TURN_ID, principal=STUDENT)
    second = get_knowledge_map(TURN_ID, principal=STUDENT)
    assert first == second


def test_map_without_plan_still_shows_course(db):
    _seed(steps=(), with_plan=False)
    view = get_knowledge_map(TURN_ID, principal=STUDENT)
    refs = [node.node_ref for node in view.nodes]
    assert refs == ["kp-2.1", "kp-2.2", "kp-2.3"]
    levels = {node.node_ref: node.level for node in view.nodes}
    # 没有任何证据：不猜水平，标"证据不足"。
    assert set(levels.values()) == {"insufficient"}


def test_map_access_is_scoped(db):
    _seed()
    get_knowledge_map(TURN_ID, principal=TEACHER)  # 教师看本班
    with pytest.raises(ApiError) as error:
        get_knowledge_map(TURN_ID, principal=OTHER_STUDENT)
    assert error.value.status_code == 404
    assert error.value.code == "TURN_NOT_FOUND"

    with pytest.raises(ApiError) as missing:
        get_knowledge_map("turn-nope", principal=STUDENT)
    assert missing.value.status_code == 404
    assert missing.value.code == "TURN_NOT_FOUND"
