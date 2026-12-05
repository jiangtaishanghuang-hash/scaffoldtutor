from __future__ import annotations

import json

import pytest

from api import db as api_db
from api.auth.models import Principal, Role
from api.errors import ApiError
from api.routes import turns as turns_module
from api.routes.turns import generate_turn_plan, reject_turn_plan
from api.schemas import PlanGenerateRequest, PlanMaterialItem, PlanRejectRequest
from plan.generator import ModelResponse
from plan.model_client import ModelUnavailable

CREATED_AT = "2026-01-01T00:00:00+00:00"

STUDENT = Principal(
    user_id="stu-001",
    username="stu-001",
    display_name="stu-001",
    role=Role.STUDENT,
    class_id="cls-001",
    class_name="一班",
)

VALID_PAYLOAD = {
    "nodes": [{"node_id": "a", "node_ref": "lesson"}],
    "dependencies": [],
}


class FakeModelClient:
    def __init__(self, responses) -> None:
        self.responses = list(responses)
        self.calls = 0
        self.messages = []

    def complete(self, messages, *, timeout_s):
        self.messages = messages
        index = min(self.calls, len(self.responses) - 1)
        item = self.responses[index]
        self.calls += 1
        if isinstance(item, BaseException):
            raise item
        return item


def _response(payload: dict | None = None) -> ModelResponse:
    return ModelResponse(
        text=json.dumps(payload if payload is not None else VALID_PAYLOAD),
        finish_reason="stop",
        model_id="fake-model",
        elapsed_ms=1,
    )


@pytest.fixture()
def db(tmp_path, monkeypatch):
    monkeypatch.setenv("DB_PATH", str(tmp_path / "plan_api.db"))
    assert api_db.init_db() is True
    yield


def _insert_turn(
    turn_id: str,
    *,
    student_id: str = "stu-001",
    status: str = "DRAFT",
    seq: int = 1,
    plan_version: int | None = None,
) -> None:
    conn = api_db.get_connection()
    try:
        with conn:
            conn.execute(
                "INSERT INTO turns "
                "(turn_id, student_id, topic, status, seq, plan_version, "
                "created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    turn_id,
                    student_id,
                    "二次函数",
                    status,
                    seq,
                    plan_version,
                    CREATED_AT,
                    CREATED_AT,
                ),
            )
    finally:
        conn.close()


def _insert_version(
    turn_id: str,
    version: int,
    *,
    status: str = "applied",
    source: str = "initial",
    content_state: str = "metadata_only",
) -> None:
    conn = api_db.get_connection()
    try:
        with conn:
            conn.execute(
                "INSERT INTO plan_versions "
                "(version_id, turn_id, version, status, source, plan_content, "
                "content_state, reason, created_by, created_at, applied_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, NULL, 'system', ?, ?)",
                (
                    f"ver-{turn_id}-{version}",
                    turn_id,
                    version,
                    status,
                    source,
                    json.dumps({"plan_id": None, "nodes": [], "dependencies": []}),
                    content_state,
                    CREATED_AT,
                    CREATED_AT if status == "applied" else None,
                ),
            )
    finally:
        conn.close()


def _versions(turn_id: str) -> list[dict[str, object]]:
    conn = api_db.get_connection()
    try:
        rows = conn.execute(
            "SELECT version, status, source, content_state, reason, created_by, "
            "rebased_from FROM plan_versions WHERE turn_id = ? ORDER BY version",
            (turn_id,),
        ).fetchall()
    finally:
        conn.close()
    return [dict(row) for row in rows]


def _pointer(turn_id: str) -> object:
    conn = api_db.get_connection()
    try:
        row = conn.execute(
            "SELECT plan_version FROM turns WHERE turn_id = ?", (turn_id,)
        ).fetchone()
    finally:
        conn.close()
    return None if row is None else row["plan_version"]


def test_generate_success_returns_201_with_plan(db, monkeypatch) -> None:
    _insert_turn("t-1")
    fake = FakeModelClient([_response()])
    monkeypatch.setattr(turns_module, "_get_model_client", lambda: fake)

    result = generate_turn_plan(
        "t-1",
        PlanGenerateRequest(goal="掌握二次函数", whitelist=["lesson"]),
        STUDENT,
    )

    assert result.turn_id == "t-1"
    assert result.plan_version == 1
    assert result.attempts == 1
    assert result.validated is True
    assert [node["node_id"] for node in result.plan.nodes] == ["a"]
    assert result.plan.dependencies == []
    assert fake.calls == 1

    versions = _versions("t-1")
    assert [(item["version"], item["status"], item["source"]) for item in versions] == [
        (1, "applied", "initial")
    ]
    assert _pointer("t-1") == 1


def test_generate_uses_saved_student_session_preference(db, monkeypatch) -> None:
    from api.preferences_service import update_preferences

    conn = api_db.get_connection()
    try:
        with conn:
            conn.execute(
                "INSERT INTO classes (class_id, name, teacher_id, created_at) "
                "VALUES ('cls-001', '一班', 'teacher-1', ?)",
                (CREATED_AT,),
            )
            conn.execute(
                "INSERT INTO accounts (user_id, username, display_name, role, class_id, "
                "password_digest, created_at) VALUES (?, 'stu-001', '小明', 'student', "
                "'cls-001', 'x', ?)",
                (STUDENT.user_id, CREATED_AT),
            )
            update_preferences(
                conn,
                user_id=STUDENT.user_id,
                explanation_style="step_by_step",
                session_minutes=45,
                learning_goal="",
            )
    finally:
        conn.close()
    _insert_turn("t-1")
    fake = FakeModelClient([_response()])
    monkeypatch.setattr(turns_module, "_get_model_client", lambda: fake)

    generate_turn_plan(
        "t-1",
        PlanGenerateRequest(goal="掌握二次函数", whitelist=["lesson"]),
        STUDENT,
    )

    assert "约 45 分钟" in fake.messages[1].content


def test_generate_uses_env_whitelist_when_request_omits_it(db, monkeypatch) -> None:
    # 白名单属于课程配置：请求不带时按 PLAN_NODE_WHITELIST 兜底，
    # 否则学生端"生成计划"永远拿不到 201。
    monkeypatch.setenv("PLAN_NODE_WHITELIST", " lesson , extra ")
    _insert_turn("t-1")
    fake = FakeModelClient([_response()])
    monkeypatch.setattr(turns_module, "_get_model_client", lambda: fake)

    result = generate_turn_plan(
        "t-1",
        PlanGenerateRequest(goal="掌握二次函数"),
        STUDENT,
    )

    assert result.plan_version == 1
    assert result.validated is True
    assert fake.calls == 1


def test_generate_without_whitelist_or_config_reports_422(db, monkeypatch) -> None:
    monkeypatch.delenv("PLAN_NODE_WHITELIST", raising=False)
    _insert_turn("t-1")
    fake = FakeModelClient([_response()])
    monkeypatch.setattr(turns_module, "_get_model_client", lambda: fake)

    with pytest.raises(ApiError) as exc_info:
        generate_turn_plan(
            "t-1",
            PlanGenerateRequest(goal="掌握二次函数"),
            STUDENT,
        )

    assert exc_info.value.status_code == 422
    assert exc_info.value.code == "PLAN_WHITELIST_MISSING"
    # 白名单缺失要在调模型之前拦下，避免白烧一次调用。
    assert fake.calls == 0


def _steps(turn_id: str) -> list[dict[str, object]]:
    conn = api_db.get_connection()
    try:
        rows = conn.execute(
            "SELECT node_ref, status, order_no FROM steps "
            "WHERE turn_id = ? ORDER BY order_no",
            (turn_id,),
        ).fetchall()
    finally:
        conn.close()
    return [dict(row) for row in rows]


def test_materials_fall_back_to_linear_plan_when_model_unavailable(
    db, monkeypatch
) -> None:
    """没配模型也能用「课程资料」出计划：按资料顺序串成链，来源标注 materials。"""

    monkeypatch.delenv("PLAN_NODE_WHITELIST", raising=False)
    _insert_turn("t-1")
    fake = FakeModelClient([ModelUnavailable("no model configured")])
    monkeypatch.setattr(turns_module, "_get_model_client", lambda: fake)

    response = generate_turn_plan(
        "t-1",
        PlanGenerateRequest(
            goal="两周内掌握二次函数",
            materials=[
                PlanMaterialItem(node_ref="kp-2.1", title="二次函数基础"),
                PlanMaterialItem(node_ref="kp-2.2", title="顶点与最值"),
            ],
        ),
        STUDENT,
    )

    assert response.plan_source == "materials"
    assert response.plan_version == 1
    assert [node["node_ref"] for node in response.plan.nodes] == [
        "kp-2.1",
        "kp-2.2",
    ]
    assert response.plan.dependencies == [{"from_node": "n1", "to_node": "n2"}]
    # 材料化也要真的落步：资料两条 → 执行图两步。
    assert len(_steps("t-1")) == 2


def test_materials_become_the_default_whitelist(db, monkeypatch) -> None:
    """模型输出越出资料集合的节点必须被校验器拦下（不落库）。"""

    monkeypatch.delenv("PLAN_NODE_WHITELIST", raising=False)
    _insert_turn("t-1")
    fake = FakeModelClient([_response({"nodes": [{"node_id": "a", "node_ref": "kp-9.9"}], "dependencies": []})])
    monkeypatch.setattr(turns_module, "_get_model_client", lambda: fake)

    with pytest.raises(ApiError) as exc_info:
        generate_turn_plan(
            "t-1",
            PlanGenerateRequest(
                goal="掌握二次函数",
                materials=[PlanMaterialItem(node_ref="kp-2.1", title="二次函数基础")],
            ),
            STUDENT,
        )

    # 校验失败会重试一次，终态是 GENERATION_FAILED（500），但关键是不能落库：
    # 越出白名单的计划永远不会出现在版本与执行图里。
    assert exc_info.value.status_code == 500
    assert _versions("t-1") == []
    assert _steps("t-1") == []


def test_materials_path_keeps_model_when_it_answers(db, monkeypatch) -> None:
    """有模型时资料只当白名单，计划仍由模型给形状（来源标注 model）。"""

    monkeypatch.delenv("PLAN_NODE_WHITELIST", raising=False)
    _insert_turn("t-1")
    fake = FakeModelClient(
        [_response({"nodes": [{"node_id": "a", "node_ref": "kp-2.1"}], "dependencies": []})]
    )
    monkeypatch.setattr(turns_module, "_get_model_client", lambda: fake)

    response = generate_turn_plan(
        "t-1",
        PlanGenerateRequest(
            goal="掌握二次函数",
            materials=[PlanMaterialItem(node_ref="kp-2.1", title="二次函数基础")],
        ),
        STUDENT,
    )

    assert response.plan_source == "model"
    assert fake.calls == 1


def test_reject_rejected_when_turn_not_pending_gate(db) -> None:
    _insert_turn("t-1", status="DRAFT", seq=2, plan_version=1)
    _insert_version("t-1", 1)

    with pytest.raises(ApiError) as exc_info:
        reject_turn_plan(
            "t-1",
            PlanRejectRequest(reason="节点顺序不合理"),
            STUDENT,
        )

    assert exc_info.value.status_code == 409
    assert exc_info.value.code == "GENERATION_STATE_NOT_ALLOWED"
    assert len(_versions("t-1")) == 1
    assert _pointer("t-1") == 1


def test_reject_after_pending_gate_creates_pending_version(db) -> None:
    _insert_turn("t-1", status="PENDING_GATE", seq=3, plan_version=1)
    _insert_version("t-1", 1)

    result = reject_turn_plan(
        "t-1",
        PlanRejectRequest(reason="节点顺序不合理", suggestions=["增加一道综合练习"]),
        STUDENT,
    )

    assert result.turn_id == "t-1"
    assert result.version == 2
    assert result.plan_status == "pending"
    assert result.next_action == "regenerate"

    versions = _versions("t-1")
    assert len(versions) == 2
    created = versions[-1]
    assert created["version"] == 2
    assert created["status"] == "pending"
    assert created["source"] == "direct"
    assert created["content_state"] == "metadata_only"
    assert created["reason"] == "节点顺序不合理"
    assert created["created_by"] == "stu-001"
    assert created["rebased_from"] == 1

    # 驳回不推进生效指针，也不改任务状态。
    assert _pointer("t-1") == 1


def test_reject_absent_and_foreign_turn_both_404(db) -> None:
    _insert_turn("other", student_id="stu-002", status="PENDING_GATE", seq=3, plan_version=1)
    _insert_version("other", 1)

    with pytest.raises(ApiError) as absent:
        reject_turn_plan("missing", PlanRejectRequest(reason="x"), STUDENT)
    with pytest.raises(ApiError) as foreign:
        reject_turn_plan("other", PlanRejectRequest(reason="x"), STUDENT)

    assert absent.value.status_code == 404
    assert foreign.value.status_code == 404
    assert absent.value.code == foreign.value.code == "TURN_NOT_FOUND"
    assert absent.value.message == foreign.value.message
