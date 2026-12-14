from __future__ import annotations

import json

import pytest

from api import db as api_db
from api.auth.models import Principal, Role
from api.errors import ApiError
from api.routes.evaluations import (
    confirm_evaluation,
    get_evaluation,
    evaluations_summary,
    generate_evaluation_draft,
    get_student_evaluation,
    list_evaluations,
    reject_evaluation,
)
from api.schemas import (
    EvaluationConfirmRequest,
    EvaluationDraftRequest,
    EvaluationRejectRequest,
)
from evaluations import breaker as breaker_module
from evaluations import evidence as evidence_module
from evaluations import store as evaluation_store
from submissions.service import record_submission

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
    # B4：终审只改 score，AI 起草分留在 ai_score 里，差异因此可复算。
    assert confirmed.ai_score == 33

    visible = get_student_evaluation("turn-1", principal=STUDENT)
    assert visible.score == 90
    assert visible.ai_score == 33
    assert visible.comment == "结构清晰"


def test_draft_pins_evidence_identity_before_catalog_shifts(db):
    response = _draft(evidence_refs=["E2"])

    conn = api_db.get_connection()
    try:
        before = conn.execute(
            "SELECT evidence_refs, evidence_pins FROM evaluations "
            "WHERE evaluation_id = ?",
            (response.evaluation.evaluation_id,),
        ).fetchone()
        assert json.loads(before["evidence_refs"]) == ["E2"]
        pins = json.loads(before["evidence_pins"])
        assert pins == [
            {
                "code": "E2",
                "kind": "step",
                "ref_id": "st-2",
                "label": "n-2 · RUNNING",
                "occurred_at": CREATED_AT,
            }
        ]

        conn.execute("BEGIN IMMEDIATE")
        record_submission(
            conn,
            turn_id="turn-1",
            student_id=STUDENT.user_id,
            content="新增提交会让步骤的展示 E 编号后移",
            node_ref="n-2",
        )
        conn.commit()

        after = conn.execute(
            "SELECT evidence_pins FROM evaluations WHERE evaluation_id = ?",
            (response.evaluation.evaluation_id,),
        ).fetchone()
        assert json.loads(after["evidence_pins"]) == pins

        stored = evaluation_store.get_evaluation(
            conn, response.evaluation.evaluation_id
        )
        assert stored is not None
        resolved, pin_missing = evidence_module.resolve_pins(
            conn, "turn-1", stored.evidence_pins
        )
        assert pin_missing is False
        assert resolved[0]["ref_id"] == "st-2"
        assert resolved[0]["label"] == "n-2 · RUNNING"

        _, legacy_pin_missing = evidence_module.resolve_pins(conn, "turn-1", [])
        assert legacy_pin_missing is True
    finally:
        conn.close()


def test_teacher_evaluation_response_resolves_submission_and_marks_legacy_pin(
    db,
) -> None:
    conn = api_db.get_connection()
    try:
        conn.execute("BEGIN IMMEDIATE")
        submission = record_submission(
            conn,
            turn_id="turn-1",
            student_id=STUDENT.user_id,
            content="先列出已知条件，再推导函数关系。",
            node_ref="n-1",
        )
        conn.commit()
    finally:
        conn.close()

    response = _draft(evidence_refs=["E1"])
    item = response.evaluation.evidence_items[0]
    assert item.kind == "submission"
    assert item.ref_id == submission.submission_id
    assert item.content == submission.content
    assert response.evaluation.pin_missing is False

    conn = api_db.get_connection()
    try:
        conn.execute(
            "UPDATE evaluations SET evidence_pins = '[]' WHERE evaluation_id = ?",
            (response.evaluation.evaluation_id,),
        )
        conn.commit()
    finally:
        conn.close()

    legacy = get_evaluation(response.evaluation.evaluation_id, principal=TEACHER)
    assert legacy.evidence_refs == ["E1"]
    assert legacy.evidence_items == []
    assert legacy.pin_missing is True


def test_forged_ref_invalidates_whole_draft_and_opens_breaker(db):
    response = _draft(evidence_refs=["E1", "E9"])

    # 规格 5.2.1.1：含伪造引用的结论必须作废，不能当正式草稿落盘；
    # 但批改不停止——同一响应里给一份规则降级草稿供教师终审。
    assert response.evaluation.state == "draft"
    assert response.evaluation.degraded is True
    assert response.evaluation.degrade_reason == "evidence_invalid"
    assert response.evaluation.score is None
    assert response.evaluation.evidence_refs == ["E1"]
    assert response.invalid_refs == ["E9"]
    assert response.breaker.state == "OPEN"

    conn = api_db.get_connection()
    try:
        events = conn.execute(
            "SELECT COUNT(*) AS total FROM events "
            "WHERE type = 'EVALUATION_INVALIDATED'"
        ).fetchone()
        audit = conn.execute(
            "SELECT COUNT(*) AS total FROM evaluations WHERE state = 'invalidated'"
        ).fetchone()
    finally:
        conn.close()
    assert int(events["total"]) == 1
    assert int(audit["total"]) == 1

    hidden = list_evaluations(
        class_id=None,
        include_invalidated=False,
        limit=50,
        principal=TEACHER,
    )
    # 作废的审计记录不进教师视野，降级草稿仍待批改。
    assert hidden.total == 1
    assert hidden.items[0].degraded is True

    shown = list_evaluations(
        class_id=None,
        include_invalidated=True,
        limit=50,
        principal=TEACHER,
    )
    assert shown.total == 2


def test_each_forged_ref_counts_as_one_failure(db):
    # S4 逐引用记账：混进真引用也无济于事，伪造 2 枚编号就是 2 次证据失败，
    # 否则"假一点"永远够不到比例阈值，统计口径反而替伪造者稀释事故。
    response = _draft(evidence_refs=["E1", "E8", "E9"])

    assert response.invalid_refs == ["E8", "E9"]
    assert response.breaker.state == "OPEN"
    assert response.breaker.failure_count == 2


def test_breaker_open_produces_degraded_rule_draft(db):
    _draft(evidence_refs=["E9"])  # 一次硬伪造即 OPEN

    degraded = _draft()

    assert degraded.evaluation.state == "draft"
    assert degraded.evaluation.degraded is True
    assert degraded.evaluation.degrade_reason == "breaker_open"
    assert degraded.evaluation.score is None
    assert degraded.evaluation.evidence_refs == []
    assert degraded.breaker.state == "OPEN"
    # 降级路径不记账：失败计数不应被"批改不停止"的出口再次叠加。
    assert degraded.breaker.failure_count == 1

    confirm_evaluation(
        degraded.evaluation.evaluation_id,
        EvaluationConfirmRequest(score=60, comment="人工终审"),
        principal=TEACHER,
    )
    visible = get_student_evaluation("turn-1", principal=STUDENT)
    assert visible.score == 60


def test_breaker_unreadable_falls_back_to_degraded_draft(db, monkeypatch):
    """熔断状态读不出来时，如实回 UNKNOWN，并照常给降级草稿。"""

    def _boom(conn, scope_id):
        raise api_db.sqlite3.Error("breaker table unavailable")

    monkeypatch.setattr(breaker_module, "refresh", _boom)

    outcome = _draft()

    assert outcome.evaluation.degraded is True
    assert outcome.evaluation.degrade_reason == "breaker_unreadable"
    assert outcome.evaluation.score is None
    assert outcome.breaker.state == "UNKNOWN"
    assert outcome.breaker.scope_id == "c-1"


def test_degraded_material_insufficient_draft(db):
    _draft(evidence_refs=["E9"])

    conn = api_db.get_connection()
    try:
        conn.execute("DELETE FROM steps WHERE turn_id = 'turn-1'")
        conn.commit()
    finally:
        conn.close()

    degraded = _draft()

    assert degraded.evaluation.degraded is True
    assert degraded.evaluation.degrade_reason == "material_insufficient"
    assert degraded.evaluation.score is None
    assert degraded.evaluation.comment is None
    assert "材料不足" in degraded.evaluation.feedback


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


def test_two_rejections_trip_ratio_breaker(db):
    """驳回不再被当成"什么都没发生"：连续两次驳回即触发比例熔断。"""
    first = reject_evaluation(
        _draft().evaluation.evaluation_id,
        EvaluationRejectRequest(reason="证据不足，无法核对"),
        principal=TEACHER,
    )
    assert first.evaluation.state == "invalidated"
    assert first.evaluation.invalidated_reason == "teacher_rejected"
    assert first.evaluation.comment == "证据不足，无法核对"
    # 1 份失败样本 < MIN_SAMPLES(2)，还不该开闸。
    assert first.breaker.state == "CLOSED"
    assert first.breaker.failure_count == 1

    second = reject_evaluation(
        _draft().evaluation.evaluation_id,
        EvaluationRejectRequest(reason="还是没有可核对证据"),
        principal=TEACHER,
    )
    assert second.breaker.state == "OPEN"
    assert second.breaker.failure_count == 2

    # 熔断后不再调用模型，直接给规则降级稿（批改不停止）。
    degraded = _draft()
    assert degraded.evaluation.degraded is True
    assert degraded.evaluation.degrade_reason == "breaker_open"


def test_confirm_records_success_sample(db):
    response = _draft()
    assert response.breaker.state == "CLOSED"

    confirm_evaluation(
        response.evaluation.evaluation_id,
        EvaluationConfirmRequest(score=40),
        principal=TEACHER,
    )

    conn = api_db.get_connection()
    try:
        row = conn.execute(
            "SELECT success_count FROM evaluation_breakers WHERE scope_id = 'c-1'"
        ).fetchone()
    finally:
        conn.close()
    assert row is not None and int(row["success_count"]) == 1


def test_breaker_scope_can_be_teacher(db, monkeypatch):
    monkeypatch.setenv("EVAL_BREAKER_SCOPE", "teacher")
    _draft(evidence_refs=["E9"])

    conn = api_db.get_connection()
    try:
        scopes = [
            str(row["scope_id"])
            for row in conn.execute(
                "SELECT scope_id FROM evaluation_breakers"
            ).fetchall()
        ]
    finally:
        conn.close()
    assert scopes == ["teacher:t-1"]


def test_class_summary_counts_and_diff(db):
    response = _draft()
    confirm_evaluation(
        response.evaluation.evaluation_id,
        EvaluationConfirmRequest(score=60),
        principal=TEACHER,
    )

    summary = evaluations_summary("c-1", principal=TEACHER)
    assert summary.class_id == "c-1"
    assert (summary.total, summary.confirmed, summary.draft) == (1, 1, 0)
    assert summary.invalidated == 0
    assert summary.mean_abs_diff == 27.0  # |60 - 33|
    assert summary.hit_rate == 0.0


def test_draft_uses_model_when_available(db, monkeypatch):
    from evaluations import model_draft as model_draft_module

    def fake_try_generate(*args, **kwargs):
        return model_draft_module.ModelDraft(
            refs=["E1", "E2", "E3"],
            score=77,
            comment="依据 E1、E2 的证据，步骤推进清楚，但关键说明还缺一步。",
            feedback="请补上 E3 对应的复盘，再说明为什么这样选择。",
            model_id="fake-model",
        )

    monkeypatch.setattr(model_draft_module, "try_generate", fake_try_generate)
    response = _draft()
    assert response.evaluation.score == 77
    assert "E1" in (response.evaluation.comment or "")
    assert "E3" in (response.evaluation.feedback or "")
    assert response.evaluation.ai_score == 77


def test_model_draft_rejects_invented_evidence(db):
    from evaluations import model_draft as model_draft_module
    from infra.model_http import ModelResponse

    class FakeClient:
        configured = True

        def complete(self, *args, **kwargs):
            return ModelResponse(
                text='{"score": 88, "comment": "依据 E9 给出结论", "feedback": "继续"}',
                finish_reason="stop",
                model_id="fake-model",
                elapsed_ms=1,
            )

    conn = api_db.get_connection()
    try:
        result = model_draft_module.try_generate(
            conn, turn_id="turn-1", proposed_refs=["E1", "E2", "E3"], client=FakeClient()
        )
    finally:
        conn.close()
    assert result is None
