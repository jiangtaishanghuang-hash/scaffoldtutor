"""教师端 AI 助手：三类只读生成（无模型 key 时回退规则）。"""
from __future__ import annotations

import json

import pytest

from api import db as api_db
from api.auth.models import Principal, Role
from api.errors import ApiError
from api import teacher_copilot as copilot_service
from api.routes import teacher_copilot as copilot_routes
from api.teacher_copilot import generate_class_report_ai

TEACHER = Principal(
    user_id="t-001", username="t-001", display_name="教师一",
    role=Role.TEACHER, class_id=None, class_name=None,
)
OTHER = Principal(
    user_id="t-999", username="t-999", display_name="教师九",
    role=Role.TEACHER, class_id=None, class_name=None,
)


@pytest.fixture()
def db(tmp_path, monkeypatch):
    monkeypatch.setenv("DB_PATH", str(tmp_path / "copilot.db"))
    assert api_db.init_db() is True
    yield


def _seed() -> None:
    conn = api_db.get_connection()
    try:
        with conn:
            conn.execute(
                "INSERT INTO classes (class_id, name, teacher_id, created_at) VALUES (?,?,?,?)",
                ("cls-1", "一班", "t-001", "2026-01-01T00:00:00+00:00"),
            )
            for uid, name in (("stu-1", "学生一"), ("stu-2", "学生二"), ("t-001", "教师一")):
                conn.execute(
                    "INSERT INTO accounts (user_id, username, password_digest, role, class_id, display_name, created_at) "
                    "VALUES (?,?,?,?,?,?,?)",
                    (uid, uid, "x" * 64, "teacher" if uid == "t-001" else "student", "cls-1", name,
                     "2026-01-01T00:00:00+00:00"),
                )
            conn.execute(
                "INSERT INTO turns (turn_id, student_id, topic, status, seq, created_at, updated_at) "
                "VALUES (?,?,?,?,1,?,?)",
                ("turn-1", "stu-1", "二次函数", "RUNNING",
                 "2026-01-02T00:00:00+00:00", "2026-01-02T00:00:00+00:00"),
            )
            for i, (level, node) in enumerate(((1, "kp-2.1"), (2, "kp-2.1"), (1, "kp-2.2")), start=1):
                conn.execute(
                    "INSERT INTO events (event_id, turn_id, type, payload, seq, created_at) "
                    "VALUES (?,?,?,?,?,?)",
                    (f"ev-{i}", "turn-1", "HINT_SHOWN",
                     json.dumps({"level": level, "node_ref": node}), i,
                     "2026-01-02T00:00:00+00:00"),
                )
            conn.execute(
                "INSERT INTO steps (step_id, turn_id, node_ref, status, order_no, created_at) "
                "VALUES (?,?,?,?,1,?)",
                ("step-1", "turn-1", "kp-2.1", "RUNNING",
                 "2026-01-02T00:00:00+00:00"),
            )
    finally:
        conn.close()


@pytest.fixture(autouse=True)
def _no_model(monkeypatch):
    monkeypatch.setattr(copilot_service, "_model_json", lambda *a, **k: (None, ""))
    yield


def test_report_ai_rule_fallback(db):
    _seed()
    result = copilot_routes.class_report_ai("cls-1", days=7, principal=TEACHER)
    assert result.source == "rule"
    assert result.class_id == "cls-1"
    assert result.summary
    assert result.findings and result.actions


def test_intervention_ai_distribution_and_suggestion(db):
    _seed()
    result = copilot_routes.class_intervention_ai("cls-1", "kp-2.1", principal=TEACHER)
    assert result.source == "rule"
    assert result.node_ref == "kp-2.1"
    assert [(x.level, x.count) for x in result.hint_levels] == [(1, 1), (2, 1)]
    assert result.student_count == 1
    assert result.actions


def test_intervention_counts_students_once_across_turns_and_statuses(db):
    _seed()
    conn = api_db.get_connection()
    try:
        with conn:
            conn.execute(
                "INSERT INTO turns (turn_id, student_id, topic, status, seq, created_at, updated_at) "
                "VALUES (?,?,?,?,2,?,?)",
                ("turn-2", "stu-1", "二次函数", "DONE",
                 "2026-01-03T00:00:00+00:00", "2026-01-03T00:00:00+00:00"),
            )
            conn.execute(
                "INSERT INTO steps (step_id, turn_id, node_ref, status, order_no, created_at) "
                "VALUES (?,?,?,?,1,?)",
                ("step-2", "turn-2", "kp-2.1", "DONE",
                 "2026-01-03T00:00:00+00:00"),
            )
    finally:
        conn.close()
    result = copilot_routes.class_intervention_ai("cls-1", "kp-2.1", principal=TEACHER)
    assert result.student_count == 1
    assert len(result.students) == 1
    assert sum(item.count for item in result.status_counts) == 1
    assert [(item.status, item.count) for item in result.status_counts] == [("DONE", 1)]


def test_lesson_draft_from_class_state(db):
    _seed()
    result = copilot_routes.class_lesson_draft("cls-1", topic="二次函数顶点", principal=TEACHER)
    assert result.source == "rule"
    assert result.topic == "二次函数顶点"
    assert result.objectives and result.questions and result.exit_ticket


def test_other_teacher_gets_404(db):
    _seed()
    with pytest.raises(ApiError) as exc:
        copilot_routes.class_report_ai("cls-1", days=7, principal=OTHER)
    assert exc.value.status_code == 404


def test_report_service_does_not_write(db):
    _seed()
    conn = api_db.get_connection()
    try:
        before = conn.execute("SELECT COUNT(*) AS n FROM events").fetchone()["n"]
    finally:
        conn.close()
    generate_class_report_ai(api_db.get_connection(), class_id="cls-1", days=7)
    conn = api_db.get_connection()
    try:
        after = conn.execute("SELECT COUNT(*) AS n FROM events").fetchone()["n"]
    finally:
        conn.close()
    assert after == before
