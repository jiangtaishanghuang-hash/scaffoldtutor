"""P1：前测/起点自评。

直接调用路由函数（不经过 HTTP），验证：
- 判定三档（mastered / needs_review / unknown）由后端算，前端只提交作答；
- 落库 + 同事务落 ASSESSMENT 事件，回合状态不变，payload 不含答案原文；
- 同一 (回合, 知识点) 重复提交按节点替换，不是追加；
- 越权与不存在同码、未知题号 422。
"""

from __future__ import annotations

import json

import pytest

from api import db as api_db
from api.auth.models import Principal, Role
from api.errors import ApiError
from api.routes.assessments import (
    get_assessment_form,
    list_assessments,
    submit_assessment,
)
from api.schemas import AssessmentSubmitRequest

CREATED_AT = "2026-01-01T00:00:00+00:00"
TURN_ID = "turn-p1"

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

# 与 curriculum/path_rules.yaml 的答案对齐：kp-2.1 → A/C，kp-2.2 → B/A，kp-2.3 → D。
ALL_CORRECT = {"Q1": "A", "Q2": "C", "Q3": "B", "Q4": "A", "Q5": "D"}


@pytest.fixture()
def db(tmp_path, monkeypatch):
    monkeypatch.setenv("DB_PATH", str(tmp_path / "assessments.db"))
    assert api_db.init_db() is True
    yield


def _seed_turn(*, status: str = "DRAFT") -> None:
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
    finally:
        conn.close()


def _error_code(exc: ApiError) -> str:
    return str(exc.code)


def test_judgement_levels_are_computed_by_backend(db):
    _seed_turn()
    response = submit_assessment(
        TURN_ID,
        AssessmentSubmitRequest(answers={"Q1": "A", "Q2": "B", "Q3": "B"}),
        principal=STUDENT,
    )
    levels = {item.node_ref: item.level for item in response.items}
    assert levels == {
        "kp-2.1": "needs_review",  # 一对一错
        "kp-2.2": "unknown",  # 只答对一题、另一题空着
        "kp-2.3": "unknown",  # 完全没答
    }
    first = response.judgements[0]
    assert first.node_ref == "kp-2.1"
    assert [item.verdict for item in first.questions] == ["correct", "wrong"]
    assert first.questions[1].expected == "C"


def test_all_correct_marks_mastered(db):
    _seed_turn()
    response = submit_assessment(
        TURN_ID,
        AssessmentSubmitRequest(answers=ALL_CORRECT),
        principal=STUDENT,
    )
    assert {item.level for item in response.items} == {"mastered"}


def test_assessment_event_has_no_answer_text_and_keeps_status(db):
    _seed_turn()
    submit_assessment(
        TURN_ID,
        AssessmentSubmitRequest(answers={"Q1": "A", "Q2": "C"}),
        principal=STUDENT,
    )
    conn = api_db.get_connection()
    try:
        status = conn.execute(
            "SELECT status FROM turns WHERE turn_id = ?", (TURN_ID,)
        ).fetchone()["status"]
        row = conn.execute(
            "SELECT type, payload FROM events WHERE turn_id = ? ORDER BY seq DESC LIMIT 1",
            (TURN_ID,),
        ).fetchone()
        stored = conn.execute(
            "SELECT COUNT(*) AS n FROM assessments WHERE turn_id = ?", (TURN_ID,)
        ).fetchone()["n"]
    finally:
        conn.close()
    assert status == "DRAFT"  # 前测不推进回合状态
    assert row["type"] == "ASSESSMENT"
    payload = json.loads(row["payload"])
    assert payload["node_count"] == 3
    assert len(payload["assessment_ids"]) == 3
    assert "answers" not in payload
    assert stored == 3


def test_resubmission_replaces_rows_per_node(db):
    _seed_turn()
    submit_assessment(
        TURN_ID,
        AssessmentSubmitRequest(answers={"Q1": "A", "Q2": "C"}),
        principal=STUDENT,
    )
    first_ids = {
        item.node_ref: item.assessment_id for item in list_assessments(TURN_ID, principal=STUDENT).items
    }
    submit_assessment(
        TURN_ID,
        AssessmentSubmitRequest(answers=ALL_CORRECT),
        principal=STUDENT,
    )
    second = list_assessments(TURN_ID, principal=STUDENT)
    assert second.total == 3
    assert {item.level for item in second.items} == {"mastered"}
    assert all(
        item.assessment_id != first_ids[item.node_ref] for item in second.items
    )


def test_unknown_question_id_is_rejected(db):
    _seed_turn()
    with pytest.raises(ApiError) as excinfo:
        submit_assessment(
            TURN_ID,
            AssessmentSubmitRequest(answers={"Q9": "A"}),
            principal=STUDENT,
        )
    assert _error_code(excinfo.value) == "UNKNOWN_QUESTION"


def test_other_student_cannot_assess(db):
    _seed_turn()
    with pytest.raises(ApiError) as excinfo:
        submit_assessment(
            TURN_ID,
            AssessmentSubmitRequest(answers=ALL_CORRECT),
            principal=OTHER_STUDENT,
        )
    assert _error_code(excinfo.value) == "TURN_NOT_FOUND"


def test_teacher_reads_class_student_assessments_only(db):
    _seed_turn()
    submit_assessment(
        TURN_ID,
        AssessmentSubmitRequest(answers=ALL_CORRECT),
        principal=STUDENT,
    )
    assert list_assessments(TURN_ID, principal=TEACHER).total == 3
    with pytest.raises(ApiError) as excinfo:
        list_assessments(TURN_ID, principal=OTHER_TEACHER)
    assert _error_code(excinfo.value) == "TURN_NOT_FOUND"


def test_assessment_form_lists_all_questions(db):
    form = get_assessment_form(principal=STUDENT)
    assert form.course_id == "course-quadratic"
    assert [node.ref for node in form.nodes] == ["kp-2.1", "kp-2.2", "kp-2.3"]
    assert [question.id for question in form.questions] == ["Q1", "Q2", "Q3", "Q4", "Q5"]
    assert set(form.questions[0].options) == {"A", "B", "C", "D"}
    assert all(label.strip() for label in form.questions[0].options.values())


def test_form_and_submit_are_scoped_to_current_plan(db):
    _seed_turn(status="READY")
    conn = api_db.get_connection()
    try:
        with conn:
            conn.execute(
                "INSERT INTO events (event_id, turn_id, type, payload, seq, created_at) "
                "VALUES (?, ?, 'PLAN_VALIDATED', ?, 1, ?)",
                (
                    "ev-plan-scope",
                    TURN_ID,
                    json.dumps(
                        {
                            "plan_id": "plan-scope",
                            "plan_version": 1,
                            "nodes": [
                                {
                                    "node_id": "n1",
                                    "node_ref": "kp-2.1",
                                    "title": "二次函数基础与图像",
                                }
                            ],
                            "dependencies": [],
                        },
                        ensure_ascii=False,
                    ),
                    CREATED_AT,
                ),
            )
    finally:
        conn.close()

    form = get_assessment_form(turn_id=TURN_ID, principal=STUDENT)
    assert [question.id for question in form.questions] == ["Q1", "Q2"]

    with pytest.raises(ApiError) as excinfo:
        submit_assessment(
            TURN_ID,
            AssessmentSubmitRequest(answers={"Q3": "B"}),
            principal=STUDENT,
        )
    assert _error_code(excinfo.value) == "UNKNOWN_QUESTION"
