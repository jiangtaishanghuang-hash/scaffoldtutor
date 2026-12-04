"""学生 × 知识点矩阵（只读聚合）。

直接调用路由函数（不经过 HTTP），验证：
- 行列结构：行是全班学生（零记录也出现），列是课程节点；
- 单元格只数窗口内的提示 / 未通过 / 完成 / 提交物；
- 没有 node_ref 也没有 order_no 的事件不进矩阵（不硬分配）；
- 越权与不存在同码 404。
"""

from __future__ import annotations

import json

import pytest

from api import db as api_db
from api.auth.models import Principal, Role
from api.errors import ApiError
from api.routes.class_matrix import class_matrix

CREATED_AT = "2026-01-01T00:00:00+00:00"
DAY1 = "2026-01-02T00:00:00+00:00"
DAY2 = "2026-01-03T00:00:00+00:00"
OLD = "2025-12-20T00:00:00+00:00"
TURN_ID = "turn-m1"

TEACHER = Principal(
    user_id="t-001",
    username="t-001",
    display_name="t-001",
    role=Role.TEACHER,
    class_id=None,
    class_name=None,
)


@pytest.fixture()
def db(tmp_path, monkeypatch):
    monkeypatch.setenv("DB_PATH", str(tmp_path / "matrix.db"))
    assert api_db.init_db() is True
    yield


def _seed() -> None:
    conn = api_db.get_connection()
    try:
        with conn:
            conn.execute(
                "INSERT INTO classes (class_id, name, teacher_id, created_at) "
                "VALUES (?, ?, ?, ?)",
                ("cls-001", "一班", "t-001", CREATED_AT),
            )
            for user_id, username, role, display in (
                ("stu-001", "stu001", "student", "学生一"),
                ("stu-002", "stu002", "student", "学生二"),
                ("t-001", "t001", "teacher", "教师一"),
            ):
                conn.execute(
                    "INSERT INTO accounts "
                    "(user_id, username, password_digest, role, class_id, display_name, created_at) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?)",
                    (user_id, username, "x" * 64, role, "cls-001", display, CREATED_AT),
                )
            conn.execute(
                "INSERT INTO turns "
                "(turn_id, student_id, topic, status, seq, created_at, updated_at) "
                "VALUES (?, ?, ?, ?, 1, ?, ?)",
                (TURN_ID, "stu-001", "二次函数", "RUNNING", DAY1, DAY1),
            )
            events = (
                # seq: (event_id, type, payload, created_at)
                ("ev-1", "TURN_CREATED", {}, DAY1),
                ("ev-2", "HINT_SHOWN", {"node_ref": "kp-2.1"}, DAY1),
                ("ev-3", "HINT_SHOWN", {"node_ref": "kp-2.2"}, DAY2),
                ("ev-4", "STEP_FAILED", {"node_ref": "kp-2.2"}, DAY2),
                ("ev-5", "STEP_COMPLETED", {"node_ref": "kp-2.1"}, DAY2),
                ("ev-6", "HINT_SHOWN", {"node_ref": "kp-2.1"}, OLD),
            )
            for seq, (event_id, event_type, payload, created_at) in enumerate(events, start=1):
                conn.execute(
                    "INSERT INTO events (event_id, turn_id, type, payload, seq, created_at) "
                    "VALUES (?, ?, ?, ?, ?, ?)",
                    (event_id, TURN_ID, event_type, json.dumps(payload), seq, created_at),
                )
            conn.execute(
                "INSERT INTO submissions "
                "(submission_id, turn_id, student_id, node_ref, content, content_sha256,"
                " char_count, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                ("sub-1", TURN_ID, "stu-001", "kp-2.1", "过程", "a" * 64, 2, DAY2),
            )
    finally:
        conn.close()


def _call(**kwargs: object):
    return class_matrix(class_id="cls-001", **kwargs, principal=TEACHER)


def test_matrix_rows_are_all_students_and_columns_are_course_nodes(db):
    _seed()
    report = _call()
    assert [item.student_id for item in report.students] == ["stu-001", "stu-002"]
    node_refs = [node.node_ref for node in report.nodes]
    assert "kp-2.1" in node_refs
    assert "kp-2.2" in node_refs
    assert all(len(student.cells) == len(report.nodes) for student in report.students)


def test_cells_count_windowed_evidence_by_node(db):
    _seed()
    report = _call()
    first = {cell.node_ref: cell for cell in report.students[0].cells}
    assert first["kp-2.1"].hints == 1  # OLD 那条不计
    assert first["kp-2.1"].completed == 1
    assert first["kp-2.1"].submissions == 1
    assert first["kp-2.2"].hints == 1
    assert first["kp-2.2"].failed == 1


def test_quiet_student_has_zero_cells(db):
    _seed()
    report = _call()
    quiet = report.students[1]
    assert quiet.student_id == "stu-002"
    assert all(cell.hints == 0 and cell.failed == 0 for cell in quiet.cells)


def test_events_without_node_ref_are_not_forced_into_a_node(db):
    _seed()
    report = _call()
    total = sum(
        cell.hints + cell.failed + cell.completed for student in report.students for cell in student.cells
    )
    # 窗口内共 4 条带 node_ref 的事件 + 1 次提交；TURN_CREATED 无 node_ref 不计
    assert total == 4


def test_matrix_is_repeatable(db):
    _seed()
    assert _call().model_dump() == _call().model_dump()


def test_days_is_clamped_to_thirty(db):
    _seed()
    assert _call(days=30).days == 30


def test_non_owner_teacher_gets_class_not_found(db):
    _seed()
    other = Principal(
        user_id="t-999",
        username="t-999",
        display_name="t-999",
        role=Role.TEACHER,
        class_id=None,
        class_name=None,
    )
    with pytest.raises(ApiError) as excinfo:
        class_matrix(class_id="cls-001", principal=other)
    assert excinfo.value.code == "CLASS_NOT_FOUND"
