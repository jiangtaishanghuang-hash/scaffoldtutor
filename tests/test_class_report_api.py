"""班级周报（只读聚合）。

直接调用路由函数（不经过 HTTP），验证：
- 窗口右端取该班最后一条事件所在日（不取 now），同一份数据两次调用完全一致；
- 只数窗口内的事件/提交物，窗口外的不计入；
- 差异率沿用 B4 口径（confirmed 且 ai_score 非空的 |score - ai_score| <= 10 记命中）；
- 越权与不存在同码 404，未登录教师看不到别人班级。
"""

from __future__ import annotations

import json

import pytest

from api import db as api_db
from api.auth.models import Principal, Role
from api.errors import ApiError
from api.routes.class_report import class_report

CREATED_AT = "2026-01-01T00:00:00+00:00"
DAY1 = "2026-01-02T00:00:00+00:00"
DAY2 = "2026-01-03T00:00:00+00:00"
OLD = "2025-12-20T00:00:00+00:00"
TURN_ID = "turn-r1"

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


@pytest.fixture()
def db(tmp_path, monkeypatch):
    monkeypatch.setenv("DB_PATH", str(tmp_path / "report.db"))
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
                ("ev-1", "TURN_CREATED", DAY1),
                ("ev-2", "STEP_COMPLETED", DAY1),
                ("ev-3", "HINT_SHOWN", DAY1),
                ("ev-4", "HINT_SHOWN", DAY2),
                ("ev-5", "STEP_FAILED", DAY2),
                ("ev-6", "GATE_REJECTED", OLD),
                ("ev-7", "STEP_COMPLETED", OLD),
            )
            for seq, (event_id, event_type, created_at) in enumerate(events, start=1):
                conn.execute(
                    "INSERT INTO events (event_id, turn_id, type, payload, seq, created_at) "
                    "VALUES (?, ?, ?, ?, ?, ?)",
                    (event_id, TURN_ID, event_type, json.dumps({}), seq, created_at),
                )
            conn.execute(
                "INSERT INTO submissions "
                "(submission_id, turn_id, student_id, node_ref, content, content_sha256,"
                " char_count, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                ("sub-1", TURN_ID, "stu-001", "kp-2.1", "过程", "a" * 64, 2, DAY2),
            )
            conn.execute(
                "INSERT INTO submissions "
                "(submission_id, turn_id, student_id, node_ref, content, content_sha256,"
                " char_count, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                ("sub-old", TURN_ID, "stu-001", "kp-2.1", "旧", "b" * 64, 1, OLD),
            )
            for evaluation_id, state, ai_score, score, created_at in (
                ("eval-1", "confirmed", 40, 45, DAY2),
                ("eval-2", "confirmed", 60, 90, DAY2),
                ("eval-old", "confirmed", 10, 60, OLD),
            ):
                conn.execute(
                    "INSERT INTO evaluations "
                    "(evaluation_id, turn_id, state, source, score, comment, feedback,"
                    " evidence_refs, created_by, created_at, updated_at, confirmed_by,"
                    " confirmed_at, degraded, degrade_reason, evidence_hit_rate, ai_score) "
                    "VALUES (?, ?, ?, 'ai', ?, NULL, NULL, '[]', 't-001', ?, ?, 't-001', ?, 0, NULL, 1.0, ?)",
                    (
                        evaluation_id,
                        TURN_ID,
                        state,
                        score,
                        created_at,
                        created_at,
                        created_at,
                        ai_score,
                    ),
                )
    finally:
        conn.close()


def _call(**kwargs: object):
    return class_report(class_id="cls-001", **kwargs, principal=TEACHER)


def test_window_ends_at_last_event_day(db):
    _seed()
    report = _call()
    assert report.days == 7
    assert report.end_date == "2026-01-03"
    assert report.start_date == "2025-12-28"


def test_counts_only_events_inside_window(db):
    _seed()
    report = _call()
    assert report.turns == 1
    assert report.completed == 1  # OLD 那条不计
    assert report.hints == 2
    assert report.failed == 1
    assert report.rejected == 0


def test_submissions_and_evaluations_are_windowed(db):
    _seed()
    report = _call()
    assert report.submissions == 1
    assert report.confirmed_evaluations == 2
    assert report.degraded_evaluations == 0
    # 只有 eval-1/eval-2 进差异率：|45-40|=5 命中、|90-60|=30 不命中
    assert report.mean_abs_diff == 17.5
    assert report.hit_rate == 0.5


def test_students_are_listed_with_zero_rows_for_quiet_students(db):
    _seed()
    report = _call()
    assert report.student_count == 2
    assert report.active_students == 1
    names = {item.student_id: item for item in report.students}
    assert names["stu-001"].hints == 2
    assert names["stu-001"].last_activity == DAY2
    assert names["stu-002"].turns == 0
    assert names["stu-002"].last_activity is None


def test_report_is_repeatable(db):
    _seed()
    first = _call()
    second = _call()
    assert first.model_dump() == second.model_dump()


def test_wider_window_pulls_in_older_events(db):
    _seed()
    narrow = _call()
    wide = _call(days=30)
    assert narrow.completed == 1
    assert wide.completed == 2  # 旧的那条落在 30 天窗口内


def test_days_are_clamped_to_30(db):
    _seed()
    report = _call(days=90)
    assert report.days == 30


def test_other_teacher_gets_404(db):
    _seed()
    with pytest.raises(ApiError) as excinfo:
        class_report(class_id="cls-001", days=7, principal=OTHER_TEACHER)
    assert excinfo.value.status_code == 404
    assert excinfo.value.code == "CLASS_NOT_FOUND"


def test_previous_window_is_empty_without_older_events(db):
    _seed()
    report = _call()
    # OLD（2025-12-20）落在上一周期（12-21..12-27）之外
    assert report.previous_start_date == "2025-12-21"
    assert report.previous_end_date == "2025-12-27"
    assert report.previous_completed == 0
    assert report.previous_hints == 0


def test_previous_window_counts_same_way(db):
    _seed()
    conn = api_db.get_connection()
    try:
        with conn:
            for seq, (event_id, event_type) in enumerate(
                (("ev-prev-1", "STEP_COMPLETED"), ("ev-prev-2", "HINT_SHOWN")), start=8
            ):
                conn.execute(
                    "INSERT INTO events (event_id, turn_id, type, payload, seq, created_at) "
                    "VALUES (?, ?, ?, ?, ?, ?)",
                    (event_id, TURN_ID, event_type, json.dumps({}), seq, "2025-12-24T00:00:00+00:00"),
                )
    finally:
        conn.close()

    report = _call()
    assert report.previous_completed == 1
    assert report.previous_hints == 1
    # 本周口径不受影响：上一周期的事件不进主窗口
    assert report.completed == 1
    assert report.hints == 2
    students = {item.student_id: item for item in report.students}
    assert students["stu-001"].previous_completed == 1
    assert students["stu-001"].previous_hints == 1
    assert students["stu-002"].previous_hints == 0


def test_nodes_dimension_groups_by_node_ref(db):
    _seed()
    # 补一条带 node_ref 的提示事件与一条 PLAN_VALIDATED（后者提供标题映射）
    conn = api_db.get_connection()
    try:
        with conn:
            conn.execute(
                "INSERT INTO events (event_id, turn_id, type, payload, seq, created_at) "
                "VALUES (?, ?, 'HINT_SHOWN', ?, ?, ?)",
                ("ev-node", TURN_ID, json.dumps({"node_ref": "kp-2.2"}), 8, DAY1),
            )
            conn.execute(
                "INSERT INTO events (event_id, turn_id, type, payload, seq, created_at) "
                "VALUES (?, ?, 'PLAN_VALIDATED', ?, ?, ?)",
                (
                    "ev-plan",
                    TURN_ID,
                    json.dumps(
                        {
                            "plan_id": "p1",
                            "plan_version": 1,
                            "nodes": [
                                {"node_id": "n1", "node_ref": "kp-2.1", "title": "二次函数基础"},
                                {"node_id": "n2", "node_ref": "kp-2.2", "title": "顶点与最值"},
                            ],
                            "dependencies": [],
                        }
                    ),
                    9,
                    DAY1,
                ),
            )
    finally:
        conn.close()

    report = _call()
    by_ref = {item.node_ref: item for item in report.nodes}
    assert by_ref["kp-2.1"].submissions == 1
    assert by_ref["kp-2.1"].title == "二次函数基础"
    assert by_ref["kp-2.2"].hints == 1
    assert by_ref["kp-2.2"].title == "顶点与最值"
    # 排序按卡点重：kp-2.2（1 提示）在 kp-2.1（0 提示 0 未通过）之前
    assert report.nodes[0].node_ref == "kp-2.2"


def test_nodes_skip_events_without_node_ref(db):
    _seed()
    report = _call()
    # seed 里的事件与提交物都挂在 kp-2.1，没有节点的行不会凭空出现
    assert [item.node_ref for item in report.nodes] == ["kp-2.1"]


def test_unknown_class_gets_same_404(db):
    _seed()
    with pytest.raises(ApiError) as excinfo:
        class_report(class_id="cls-none", days=7, principal=TEACHER)
    assert excinfo.value.status_code == 404
    assert excinfo.value.code == "CLASS_NOT_FOUND"

