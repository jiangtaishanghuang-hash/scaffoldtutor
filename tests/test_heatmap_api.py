from __future__ import annotations

import json

import pytest

from api import db as api_db
from api.auth.models import Principal, Role
from api.errors import ApiError
from api.routes.heatmap import get_heatmap, get_heatmap_drilldown

CREATED_AT = "2026-01-01T00:00:00+00:00"

TEACHER = Principal(
    user_id="t-1",
    username="t-1",
    display_name="王老师",
    role=Role.TEACHER,
    class_id=None,
    class_name=None,
)

OTHER_TEACHER = Principal(
    user_id="t-2",
    username="t-2",
    display_name="李老师",
    role=Role.TEACHER,
    class_id=None,
    class_name=None,
)


@pytest.fixture()
def db(tmp_path, monkeypatch):
    monkeypatch.setenv("DB_PATH", str(tmp_path / "heatmap.db"))
    assert api_db.init_db() is True
    yield


def _seed(
    *,
    students: list[tuple[str, str]],
    turns: list[tuple[str, str]],
    steps: list[tuple[str, str, str, str, int]],
    hints: list[tuple[str, int]],
    events: list[tuple[str, str, str, dict, str]] | None = None,
) -> None:
    conn = api_db.get_connection()
    try:
        with conn:
            conn.execute(
                "INSERT INTO classes (class_id, name, teacher_id, created_at) "
                "VALUES (?, ?, ?, ?)",
                ("c-1", "一班", TEACHER.user_id, CREATED_AT),
            )
            conn.execute(
                "INSERT INTO accounts (user_id, username, display_name, role, "
                "class_id, password_digest, created_at) "
                "VALUES (?, ?, ?, 'teacher', ?, 'x', ?)",
                ("t-1", "t-1", TEACHER.display_name, "c-1", CREATED_AT),
            )
            for student_id, name in students:
                conn.execute(
                    "INSERT INTO accounts (user_id, username, display_name, role, "
                    "class_id, password_digest, created_at) "
                    "VALUES (?, ?, ?, 'student', ?, 'x', ?)",
                    (student_id, student_id, name, "c-1", CREATED_AT),
                )
            for turn_id, student_id in turns:
                conn.execute(
                    "INSERT INTO turns (turn_id, student_id, topic, status, seq, "
                    "created_at, updated_at) "
                    "VALUES (?, ?, '二次函数', 'RUNNING', 0, ?, ?)",
                    (turn_id, student_id, CREATED_AT, CREATED_AT),
                )
            for step_id, turn_id, node_ref, status, order_no in steps:
                conn.execute(
                    "INSERT INTO steps (step_id, turn_id, node_ref, status, "
                    "order_no, created_at) VALUES (?, ?, ?, ?, ?, ?)",
                    (step_id, turn_id, node_ref, status, order_no, CREATED_AT),
                )
            for seq, (turn_id, order_no) in enumerate(hints, start=1):
                conn.execute(
                    "INSERT INTO events (event_id, turn_id, type, payload, seq, "
                    "created_at) VALUES (?, ?, 'HINT_SHOWN', ?, ?, ?)",
                    (
                        f"ev-{turn_id}-{seq}",
                        turn_id,
                        json.dumps({"level": 1, "order_no": order_no}),
                        seq,
                        CREATED_AT,
                    ),
                )
            for offset, (event_id, turn_id, kind, payload, created_at) in enumerate(
                events or [], start=len(hints) + 1
            ):
                conn.execute(
                    "INSERT INTO events (event_id, turn_id, type, payload, seq, "
                    "created_at) VALUES (?, ?, ?, ?, ?, ?)",
                    (
                        event_id,
                        turn_id,
                        kind,
                        json.dumps(payload),
                        offset,
                        created_at,
                    ),
                )
    finally:
        conn.close()


def test_heatmap_aggregates_per_node(db):
    _seed(
        students=[("s-1", "小明"), ("s-2", "小红")],
        turns=[("t-a", "s-1"), ("t-b", "s-2")],
        steps=[
            ("st-a-1", "t-a", "n-1", "DONE", 1),
            ("st-a-2", "t-a", "n-2", "RUNNING", 2),
            ("st-b-1", "t-b", "n-1", "DONE", 1),
            ("st-b-2", "t-b", "n-2", "DONE", 2),
        ],
        hints=[("t-b", 2)],
    )

    response = get_heatmap("c-1", principal=TEACHER)

    assert response.class_id == "c-1"
    assert response.total_students == 2
    by_ref = {node.node_ref: node for node in response.nodes}
    assert set(by_ref) == {"n-1", "n-2"}

    easy = by_ref["n-1"]
    assert (easy.student_count, easy.started_count, easy.done_count) == (2, 2, 2)
    assert easy.hint_count == 0
    assert easy.heat == 0

    hard = by_ref["n-2"]
    assert (hard.student_count, hard.started_count, hard.done_count) == (2, 2, 1)
    assert hard.hint_count == 1
    # 口径：（提示 1 + 已开始未完成 1）/（学生 2 + 提示 1）= 67
    assert hard.heat == 67


def test_heatmap_pending_students_are_not_counted_as_stuck(db):
    """全员未开始的节点热度为 0，而不是 50（分母修正）。"""
    _seed(
        students=[("s-1", "小明"), ("s-2", "小红"), ("s-3", "小刚")],
        turns=[("t-a", "s-1"), ("t-b", "s-2"), ("t-c", "s-3")],
        steps=[
            ("st-a-1", "t-a", "n-1", "PENDING", 1),
            ("st-b-1", "t-b", "n-1", "PENDING", 1),
            ("st-c-1", "t-c", "n-1", "PENDING", 1),
        ],
        hints=[],
    )

    node = get_heatmap("c-1", principal=TEACHER).nodes[0]

    assert (node.started_count, node.done_count) == (0, 0)
    assert node.heat == 0
    assert node.median_minutes is None


def test_heatmap_reports_step_dwell_minutes(db):
    """停留时长来自 STEP_STARTED → STEP_COMPLETED 的真实时间差。"""
    _seed(
        students=[("s-1", "小明"), ("s-2", "小红"), ("s-3", "小刚")],
        turns=[("t-a", "s-1"), ("t-b", "s-2"), ("t-c", "s-3")],
        steps=[
            ("st-a-1", "t-a", "n-1", "DONE", 1),
            ("st-b-1", "t-b", "n-1", "DONE", 1),
            ("st-c-1", "t-c", "n-1", "DONE", 1),
        ],
        hints=[],
        events=[
            (
                "ev-a-start",
                "t-a",
                "STEP_STARTED",
                {"order_no": 1},
                "2026-01-01T00:00:00+00:00",
            ),
            (
                "ev-a-done",
                "t-a",
                "STEP_COMPLETED",
                {"order_no": 1, "has_next": False},
                "2026-01-01T00:10:00+00:00",
            ),
            (
                "ev-b-start",
                "t-b",
                "STEP_STARTED",
                {"order_no": 1},
                "2026-01-01T00:00:00+00:00",
            ),
            (
                "ev-b-done",
                "t-b",
                "STEP_COMPLETED",
                {"order_no": 1, "has_next": False},
                "2026-01-01T00:30:00+00:00",
            ),
        ],
    )

    node = get_heatmap("c-1", principal=TEACHER).nodes[0]
    assert node.median_minutes == 20.0

    drilldown = get_heatmap_drilldown("c-1", "n-1", principal=TEACHER)
    by_student = {item.student_id: item for item in drilldown.students}
    assert by_student["s-1"].minutes == 10.0
    assert by_student["s-2"].minutes == 30.0
    assert by_student["s-3"].minutes is None


def test_heatmap_drilldown_lists_students_with_hints(db):
    _seed(
        students=[("s-1", "小明"), ("s-2", "小红")],
        turns=[("t-a", "s-1"), ("t-b", "s-2")],
        steps=[
            ("st-a-1", "t-a", "n-1", "DONE", 1),
            ("st-a-2", "t-a", "n-2", "RUNNING", 2),
            ("st-b-1", "t-b", "n-1", "DONE", 1),
            ("st-b-2", "t-b", "n-2", "DONE", 2),
        ],
        hints=[("t-b", 2)],
    )

    response = get_heatmap_drilldown("c-1", "n-2", principal=TEACHER)

    assert response.class_id == "c-1"
    assert response.node_ref == "n-2"
    by_student = {item.student_id: item for item in response.students}
    assert set(by_student) == {"s-1", "s-2"}
    assert by_student["s-1"].status == "RUNNING"
    assert by_student["s-1"].hint_count == 0
    assert by_student["s-2"].status == "DONE"
    assert by_student["s-2"].hint_count == 1


def test_heatmap_hides_other_teachers_class(db):
    _seed(
        students=[("s-1", "小明")],
        turns=[("t-a", "s-1")],
        steps=[("st-a-1", "t-a", "n-1", "DONE", 1)],
        hints=[],
    )

    with pytest.raises(ApiError) as excinfo:
        get_heatmap("c-1", principal=OTHER_TEACHER)
    assert excinfo.value.status_code == 404
    assert excinfo.value.code == "CLASS_NOT_FOUND"
