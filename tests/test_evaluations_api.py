from __future__ import annotations

import pytest

from api import db as api_db
from api.auth.models import Principal, Role
from api.errors import ApiError
from api.routes.evaluations import (
    confirm_evaluation,
    generate_evaluation_draft,
    get_student_evaluation,
    list_evaluations,
)
from api.schemas import EvaluationConfirmRequest, EvaluationDraftRequest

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

STUDENT = Principal(
    user_id="s-1",
    username="s-1",
    display_name="小明",
    role=Role.STUDENT,
    class_id="c-1",
    class_name="一班",
)


@pytest.fixture()
def db(tmp_path, monkeypatch):
    monkeypatch.setenv("DB_PATH", str(tmp_path / "evaluations.db"))
    assert api_db.init_db() is True
    _seed_turn()
    yield


def _seed_turn() -> None:
    conn = api_db.get_connection()
    try:
        with conn:
            conn.execute(
                "INSERT INTO classes (class_id, name, teacher_id, created_at) "
                "VALUES ('c-1', '一班', ?, ?)",
                (TEACHER.user_id, CREATED_AT),
            )
            conn.execute(
                "INSERT INTO accounts (user_id, username, display_name, role, "
                "class_id, password_digest, created_at) "
                "VALUES ('t-1', 't-1', '王老师', 'teacher', 'c-1', 'x', ?)",
                (CREATED_AT,),
            )
            conn.execute(
                "INSERT INTO accounts (user_id, username, display_name, role, "
                "class_id, password_digest, created_at) "
                "VALUES ('s-1', 's-1', '小明', 'student', 'c-1', 'x', ?)",
                (CREATED_AT,),
            )
            conn.execute(
                "INSERT INTO turns (turn_id, student_id, topic, status, seq, "
                "created_at, updated_at) "
                "VALUES ('turn-1', 's-1', '二次函数', 'RUNNING', 0, ?, ?)",
                (CREATED_AT, CREATED_AT),
            )
            for order_no, (status, node_ref) in enumerate(
                [("DONE", "n-1"), ("RUNNING", "n-2"), ("PENDING", "n-3")],
                start=1,
            ):
                conn.execute(
                    "INSERT INTO steps (step_id, turn_id, node_ref, status, "
                    "order_no, created_at) VALUES (?, 'turn-1', ?, ?, ?, ?)",
                    (f"st-{order_no}", node_ref, status, order_no, CREATED_AT),
                )
    finally:
        conn.close()


def _draft(**overrides) -> object:
    body = EvaluationDraftRequest(class_id="c-1", **overrides)
    return generate_evaluation_draft("turn-1", body, principal=TEACHER)


def test_draft_uses_evidence_catalog_and_confirm_makes_it_visible(db):
    response = _draft()

    assert response.evaluation.state == "draft"
    assert response.evaluation.evidence_refs == ["E1", "E2", "E3"]
    assert response.evaluation.score == 33  # 1/3 步完成
    assert response.invalid_refs == []
    assert response.breaker.state == "CLOSED"

    with pytest.raises(ApiError) as invisible:
        get_student_evaluation("turn-1", principal=STUDENT)
    assert invisible.value.status_code == 404
    assert invisible.value.code == "EVALUATION_NOT_VISIBLE"

    confirmed = confirm_evaluation(
        response.evaluation.evaluation_id,
        EvaluationConfirmRequest(score=90, comment="结构清晰"),
        principal=TEACHER,
    )
    assert confirmed.state == "confirmed"
    assert confirmed.score == 90

    visible = get_student_evaluation("turn-1", principal=STUDENT)
    assert visible.score == 90
    assert visible.comment == "结构清晰"


def test_forged_ref_invalidates_whole_draft_and_opens_breaker(db):
    response = _draft(evidence_refs=["E1", "E9"])

    assert response.evaluation.state == "invalidated"
    assert response.invalid_refs == ["E9"]
    assert response.breaker.state == "OPEN"

    conn = api_db.get_connection()
    try:
        row = conn.execute(
            "SELECT COUNT(*) AS total FROM events "
            "WHERE type = 'EVALUATION_INVALIDATED'"
        ).fetchone()
    finally:
        conn.close()
    assert int(row["total"]) == 1

    hidden = list_evaluations(
        class_id=None,
        include_invalidated=False,
        limit=50,
        principal=TEACHER,
    )
    assert hidden.total == 0

    shown = list_evaluations(
        class_id=None,
        include_invalidated=True,
        limit=50,
        principal=TEACHER,
    )
    assert shown.total == 1

    with pytest.raises(ApiError) as tripped:
        _draft()
    assert tripped.value.status_code == 503
    assert tripped.value.code == "BREAKER_OPEN"


def test_empty_evidence_refs_rejected_and_nothing_persisted(db):
    with pytest.raises(ApiError) as empty:
        _draft(evidence_refs=[])
    assert empty.value.status_code == 422
    assert empty.value.code == "EMPTY_EVIDENCE"

    conn = api_db.get_connection()
    try:
        evaluations = conn.execute(
            "SELECT COUNT(*) AS total FROM evaluations"
        ).fetchone()
        breakers = conn.execute(
            "SELECT COUNT(*) AS total FROM evaluation_breakers"
        ).fetchone()
    finally:
        conn.close()
    assert int(evaluations["total"]) == 0
    assert int(breakers["total"]) == 0


def test_duplicate_evidence_refs_are_deduped(db):
    response = _draft(evidence_refs=["E1", "E1", "E2"])

    assert response.evaluation.state == "draft"
    assert response.evaluation.evidence_refs == ["E1", "E2"]


def test_confirm_rejects_other_teacher_and_non_draft(db):
    response = _draft()
    evaluation_id = response.evaluation.evaluation_id

    with pytest.raises(ApiError) as foreign:
        confirm_evaluation(
            evaluation_id,
            EvaluationConfirmRequest(score=80),
            principal=OTHER_TEACHER,
        )
    assert foreign.value.status_code == 404

    confirm_evaluation(
        evaluation_id,
        EvaluationConfirmRequest(score=80),
        principal=TEACHER,
    )
    with pytest.raises(ApiError) as twice:
        confirm_evaluation(
            evaluation_id,
            EvaluationConfirmRequest(score=81),
            principal=TEACHER,
        )
    assert twice.value.status_code == 409
    assert twice.value.code == "EVALUATION_NOT_DRAFT"
