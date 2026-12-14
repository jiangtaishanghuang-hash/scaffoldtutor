from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from api.heatmap.stages import HeatmapStage
from models import TurnStatus


class HealthResponse(BaseModel):
    status: Literal["ok", "degraded"]
    storage: Literal["ready", "unavailable"]


class TurnCreateRequest(BaseModel):
    student_id: str = Field(min_length=1, max_length=64)
    topic: str = Field(min_length=1, max_length=500)
    # 计划级人工门禁：默认关闭，开启后计划生成完停在 PENDING_GATE。
    require_plan_approval: bool = False

    @field_validator("student_id", "topic")
    @classmethod
    def _reject_blank(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("must not be blank")
        return stripped


class TurnResponse(BaseModel):
    turn_id: str
    student_id: str
    topic: str
    status: TurnStatus


class StepProgressResponse(BaseModel):
    """一次步进动作完成后的执行图视图（S1）。

    只回当前步与回合游标：前端据此决定"开始/完成"按钮是否可点，
    并用 ``seq`` 作为下一次动作的乐观并发基线。
    """

    turn_id: str
    order_no: int
    step_status: str
    turn_status: TurnStatus
    seq: int
    has_next: bool
    next_order_no: int | None


class TurnDetailTurn(BaseModel):
    id: str
    student_id: str
    plan_version: int | None = None
    status: TurnStatus
    created_at: str


class TurnDetailEvents(BaseModel):
    count: int
    last_seq: int


class TurnDetailGate(BaseModel):
    status: str


class TurnDetailResponse(BaseModel):
    turn: TurnDetailTurn
    steps: list[dict[str, object]] = Field(default_factory=list)
    events: TurnDetailEvents
    gate: TurnDetailGate | None = None


class TurnEventItem(BaseModel):
    event_id: str
    type: str
    payload: dict[str, object]
    seq: int
    created_at: str


class TurnEventListResponse(BaseModel):
    items: list[TurnEventItem]
    has_more: bool


class ErrorDetail(BaseModel):
    code: str
    message: str


class ErrorResponse(BaseModel):
    error: ErrorDetail


class TurnReplayEntry(BaseModel):
    """时间轴单条目：一条事件在推演前缀中的定位与状态着色。"""

    event_id: str
    seq: int
    type: str
    payload: dict[str, object]
    created_at: str
    from_state: str | None
    to_state: str | None
    is_transition: bool
    is_divergence: bool


class TurnReplayResponse(BaseModel):
    """回合回放结论：在 target_seq 处的前缀推演结果 + 一页时间轴条目。"""

    turn_id: str
    target_seq: int
    max_seq: int
    state: str | None
    next_seq: int
    event_count: int
    consistent: bool
    first_divergence: int | None
    divergence_reason: str | None
    matches_current: bool | None
    entries: list[TurnReplayEntry] = Field(default_factory=list)
    has_more: bool

class PlanVersionCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    mode: Literal["suggest", "direct"]
    plan: dict[str, object]
    reason: str | None = Field(default=None, max_length=500)


class PlanVersionRollbackRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reason: str | None = Field(default=None, max_length=500)


class PlanVersionView(BaseModel):
    version: int
    status: str
    source: str
    content_state: str
    reason: str | None = None
    created_by: str | None = None
    created_at: str | None = None
    applied_at: str | None = None
    superseded_by: int | None = None
    rebased_from: int | None = None
    node_count: int = 0
    dependency_count: int = 0


class PlanVersionListResponse(BaseModel):
    turn_id: str
    current_plan_version: int | None = None
    turn_status: str
    versions: list[PlanVersionView] = Field(default_factory=list)


class DiffNodeItem(BaseModel):
    node_id: str
    node_ref: str | None = None
    title: str | None = None


class DiffNodeModified(BaseModel):
    node_id: str
    changes: dict[str, dict[str, object]]


class DiffDependency(BaseModel):
    from_node: str
    to_node: str


class PlanDiffNodes(BaseModel):
    added: list[DiffNodeItem] = Field(default_factory=list)
    removed: list[DiffNodeItem] = Field(default_factory=list)
    modified: list[DiffNodeModified] = Field(default_factory=list)


class PlanDiffDependencies(BaseModel):
    added: list[DiffDependency] = Field(default_factory=list)
    removed: list[DiffDependency] = Field(default_factory=list)


class PlanDiffResponse(BaseModel):
    turn_id: str
    from_version: int
    to_version: int
    available: bool
    from_content_state: str
    to_content_state: str
    nodes: PlanDiffNodes
    dependencies: PlanDiffDependencies
    summary: dict[str, int]


class CurrentPlanBody(BaseModel):
    plan_id: str | None = None
    nodes: list[dict[str, object]] = Field(default_factory=list)
    dependencies: list[dict[str, object]] = Field(default_factory=list)


class CurrentPlanResponse(BaseModel):
    turn_id: str
    plan_version: int | None = None
    content_state: str
    available: bool
    plan: CurrentPlanBody
    source: str | None = None
    applied_at: str | None = None


class PlanMaterialItem(BaseModel):
    """课程资料里的一行知识点（教师/学生粘贴，格式 node_ref | 名称）。"""

    model_config = ConfigDict(extra="forbid")

    node_ref: str = Field(min_length=1, max_length=64)
    title: str = Field(min_length=1, max_length=200)


class PlanGenerateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    goal: str = Field(min_length=1, max_length=2000)
    whitelist: list[str] | None = None
    # 课程资料：给了就允许「资料 → 线性计划」这条不依赖模型密钥的路径，
    # 模型不可用时自动降级到这里（响应 plan_source 标注来源）。
    materials: list[PlanMaterialItem] | None = Field(default=None, max_length=12)


class PlanGenerateResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    turn_id: str
    plan_version: int = Field(ge=1)
    attempts: int = Field(ge=1, le=2)
    validated: bool
    # model = 模型生成；materials = 按课程资料顺序生成（未调用模型）
    plan_source: Literal["model", "materials"] = "model"
    plan: CurrentPlanBody


class TutorChatMessage(BaseModel):
    model_config = ConfigDict(extra="forbid")

    role: Literal["user", "assistant"]
    content: str = Field(min_length=1, max_length=2000)


class TutorChatRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    message: str = Field(min_length=1, max_length=2000)
    node_ref: str | None = Field(default=None, max_length=128)
    history: list[TutorChatMessage] = Field(default_factory=list, max_length=8)


class TutorChatResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reply: str
    model_id: str
    node_ref: str
    node_title: str
    plan_version: int = Field(ge=1)
    suggestions: list[str] = Field(default_factory=list)


class AdviceWeakNode(BaseModel):
    model_config = ConfigDict(extra="forbid")

    node_ref: str
    title: str
    status: str


class TurnAdviceResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    text: str
    source: Literal["model", "rule"]
    model_id: str
    weak_nodes: list[AdviceWeakNode]
    generated_at: str


class PlanRejectRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reason: str = Field(min_length=1, max_length=500)
    suggestions: list[str] | None = None


class PlanRejectResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    turn_id: str
    version: int = Field(ge=1)
    plan_status: str
    next_action: Literal["regenerate"]


class PlanApproveResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    turn_id: str
    gate_id: str
    plan_version: int | None = None
    status: TurnStatus
    steps_created: int = Field(ge=0)


class TeacherTurnItem(BaseModel):
    turn_id: str
    student_id: str
    student_name: str
    topic: str
    status: str
    plan_version: int | None = None
    updated_at: str


class TeacherTurnListResponse(BaseModel):
    turns: list[TeacherTurnItem] = Field(default_factory=list)


# ---------------------------------------------------------------- 知识库


class KbScopeRequest(BaseModel):
    """可见范围：班级集合，必须显式给出且不可静默收窄。"""

    model_config = ConfigDict(extra="forbid")

    class_ids: list[str] = Field(
        min_length=1,
        max_length=50,
        description="可见该知识库的班级标识集合；至少一个，禁止空集",
    )

    @field_validator("class_ids")
    @classmethod
    def _reject_blank_ids(cls, value: list[str]) -> list[str]:
        cleaned = [item.strip() for item in value]
        if any(not item for item in cleaned):
            raise ValueError("class_ids must not contain blank values")
        return cleaned


class KbSearchItem(BaseModel):
    card_id: str
    kb_id: str
    title: str
    snippet: str = Field(description="正文摘要，最多 200 字符，不含完整正文")
    updated_at: str


class KbSearchResponse(BaseModel):
    items: list[KbSearchItem] = Field(default_factory=list)
    page: int = Field(description="页码，从 1 开始")
    page_size: int = Field(description="每页条数，缺省 20，上限 50")
    total: int = Field(description="权限过滤后的命中总数，不是库内总数")


class KbLibraryCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=100)
    scope: KbScopeRequest

    @field_validator("name")
    @classmethod
    def _reject_blank_name(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("must not be blank")
        return stripped


class KbLibraryUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str | None = Field(default=None, min_length=1, max_length=100)
    scope: KbScopeRequest | None = None

    @field_validator("name")
    @classmethod
    def _reject_blank_name(cls, value: str | None) -> str | None:
        if value is None:
            return None
        stripped = value.strip()
        if not stripped:
            raise ValueError("must not be blank")
        return stripped


class KbLibraryView(BaseModel):
    kb_id: str
    name: str
    class_ids: list[str] = Field(default_factory=list)
    created_at: str
    updated_at: str


class KbLibraryListResponse(BaseModel):
    items: list[KbLibraryView] = Field(default_factory=list)
    page: int = Field(description="页码，从 1 开始")
    page_size: int = Field(description="每页条数，缺省 20，上限 50")
    total: int = Field(description="当前教师可见的知识库总数")


class KbLibraryDeleteResponse(BaseModel):
    kb_id: str
    deleted: bool


class KbCardCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    card_id: str = Field(min_length=1, max_length=64)
    title: str = Field(min_length=1, max_length=200)
    content: str = Field(min_length=1, max_length=20000)
    published: bool = Field(default=False, description="是否发布；未发布卡片不进入检索")

    @field_validator("card_id", "title", "content")
    @classmethod
    def _reject_blank(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("must not be blank")
        return stripped


class KbCardUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str | None = Field(default=None, min_length=1, max_length=200)
    content: str | None = Field(default=None, min_length=1, max_length=20000)
    published: bool | None = None

    @field_validator("title", "content")
    @classmethod
    def _reject_blank(cls, value: str | None) -> str | None:
        if value is None:
            return None
        stripped = value.strip()
        if not stripped:
            raise ValueError("must not be blank")
        return stripped


class KbCardView(BaseModel):
    card_id: str
    kb_id: str
    title: str
    content: str
    published: bool
    updated_at: str


class KbCardListResponse(BaseModel):
    items: list[KbCardView] = Field(default_factory=list)
    page: int = Field(description="页码，从 1 开始")
    page_size: int = Field(description="每页条数，缺省 20，上限 50")
    total: int = Field(description="该知识库下的卡片总数")


class KbCardDeleteResponse(BaseModel):
    card_id: str
    deleted: bool


class BreakerView(BaseModel):
    scope_id: str = Field(description="熔断记账范围，当前按班级")
    state: str = Field(description="CLOSED / HALF_OPEN / OPEN")
    failure_count: int
    success_count: int
    opened_at: str | None = None
    updated_at: str


class EvaluationEvidenceView(BaseModel):
    code: str
    kind: str
    ref_id: str
    label: str
    occurred_at: str
    content: str | None = None
    node_ref: str | None = None
    char_count: int | None = None
    event_type: str | None = None
    event_seq: int | None = None
    pin_missing: bool = False


class EvaluationView(BaseModel):
    evaluation_id: str
    turn_id: str
    state: str = Field(description="draft / confirmed / invalidated")
    source: str = Field(description="ai / teacher")
    score: int | None = None
    comment: str | None = None
    feedback: str | None = None
    evidence_refs: list[str] = Field(default_factory=list)
    evidence_items: list[EvaluationEvidenceView] = Field(default_factory=list)
    pin_missing: bool = False
    invalidated_reason: str | None = None
    degraded: bool = Field(
        default=False, description="是否为熔断降级草稿（规则预批改，无模型参与）"
    )
    degrade_reason: str | None = Field(
        default=None,
        description="降级成因：breaker_open / evidence_invalid / "
        "material_insufficient / breaker_unreadable",
    )
    evidence_hit_rate: float | None = Field(
        default=None, description="证据引用命中率（0~1）；降级草稿为空"
    )
    ai_score: int | None = Field(
        default=None, description="AI 起草时的分数快照（用于批改差异率统计）"
    )
    created_at: str
    updated_at: str
    confirmed_at: str | None = None


class EvaluationListResponse(BaseModel):
    items: list[EvaluationView] = Field(default_factory=list)
    total: int


class EvaluationDraftRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    class_id: str = Field(min_length=1, max_length=64)
    evidence_refs: list[str] | None = Field(
        default=None, description="要引用的证据编号（E1/E2…），缺省取目录前三条"
    )
    score: int | None = Field(default=None, ge=0, le=100)
    comment: str | None = Field(default=None, max_length=2000)
    feedback: str | None = Field(default=None, max_length=2000)


class EvaluationDraftResponse(BaseModel):
    evaluation: EvaluationView
    breaker: BreakerView
    invalid_refs: list[str] = Field(default_factory=list)


class EvaluationConfirmRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    score: int = Field(ge=0, le=100)
    comment: str | None = Field(default=None, max_length=2000)
    feedback: str | None = Field(default=None, max_length=2000)


class EvaluationRejectRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reason: str = Field(min_length=1, max_length=200)


class EvaluationsSummaryResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    class_id: str
    total: int
    draft: int
    confirmed: int
    invalidated: int
    degraded: int
    mean_abs_diff: float | None = None
    hit_rate: float | None = None


class HeatmapNode(BaseModel):
    node_ref: str
    title: str
    student_count: int
    started_count: int
    done_count: int
    hint_count: int
    heat: int = Field(description="0..100，越高越卡")
    median_minutes: float | None = None


class HeatmapStudent(BaseModel):
    student_id: str
    display_name: str
    status: str
    hint_count: int
    minutes: float | None = None


class HeatmapResponse(BaseModel):
    class_id: str
    total_students: int
    nodes: list[HeatmapNode] = Field(default_factory=list)


class HeatmapDrilldownResponse(BaseModel):
    class_id: str
    node_ref: str
    students: list[HeatmapStudent] = Field(default_factory=list)


class TurnHeatmapGroup(BaseModel):
    node_ref: str
    stage: HeatmapStage
    hint_count: int
    failed_count: int
    rejected_count: int
    total: int


class TurnHeatmapTopNode(BaseModel):
    node_ref: str
    density: int


class TurnHeatmapResponse(BaseModel):
    turn_id: str
    skipped: int
    groups: list[TurnHeatmapGroup] = Field(default_factory=list)
    top: list[TurnHeatmapTopNode] = Field(default_factory=list)


class TurnHeatmapEventItem(BaseModel):
    event_id: str
    seq: int
    type: str
    stage: HeatmapStage
    created_at: str
    hint_level: int | None = None
    failed_reason: str | None = None
    attempt: int | None = None


class TurnHeatmapDrilldownResponse(BaseModel):
    turn_id: str
    node_ref: str
    stage: HeatmapStage | None = None
    total: int
    truncated: bool
    items: list[TurnHeatmapEventItem] = Field(default_factory=list)


class HintRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    node_ref: str | None = Field(default=None, max_length=64)


class HintGateView(BaseModel):
    gate_id: str
    checklist: list[str] = Field(default_factory=list)
    created_at: str


class HintResponse(BaseModel):
    level: int
    text: str
    hints_remaining: int
    fallback_used: bool = False
    rejected_reason: str | None = None
    gate: HintGateView | None = None


class GateSubmitRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reflection: str = Field(min_length=1)


class GateSubmitResponse(BaseModel):
    gate_id: str
    state: str
    submitted_at: str
    next_hint_level: int


class SubmissionCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    content: str = Field(min_length=1, max_length=4000)
    node_ref: str | None = Field(default=None, max_length=64)
    supersedes_id: str | None = Field(default=None, max_length=64)

    @field_validator("content")
    @classmethod
    def _content_not_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("content must not be blank")
        return value

    @field_validator("node_ref")
    @classmethod
    def _node_ref_not_blank(cls, value: str | None) -> str | None:
        if value is not None and not value.strip():
            raise ValueError("node_ref must not be blank when provided")
        return value


class SubmissionView(BaseModel):
    submission_id: str
    turn_id: str
    node_ref: str | None = None
    char_count: int
    content: str
    created_at: str
    supersedes_id: str | None = None
    revision_no: int = Field(default=1, ge=1)


class SubmissionListResponse(BaseModel):
    items: list[SubmissionView] = Field(default_factory=list)
    total: int


class AssessmentSubmitRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    answers: dict[str, str] = Field(min_length=1, max_length=20)

    @field_validator("answers")
    @classmethod
    def _answers_are_sane(cls, value: dict[str, str]) -> dict[str, str]:
        for question_id, answer in value.items():
            if not question_id.strip() or len(question_id) > 32:
                raise ValueError("question id must be non-blank and at most 32 chars")
            if len(answer) > 32:
                raise ValueError("answer must be at most 32 chars")
        return value


class AssessmentView(BaseModel):
    assessment_id: str
    node_ref: str
    level: str
    correct_count: int
    total_count: int
    created_at: str


class AssessmentQuestionView(BaseModel):
    question_id: str
    answer: str
    expected: str
    verdict: str


class AssessmentJudgementView(BaseModel):
    node_ref: str
    level: str
    correct: int
    total: int
    questions: list[AssessmentQuestionView] = Field(default_factory=list)


class AssessmentSubmitResponse(BaseModel):
    items: list[AssessmentView] = Field(default_factory=list)
    judgements: list[AssessmentJudgementView] = Field(default_factory=list)


class AssessmentListResponse(BaseModel):
    items: list[AssessmentView] = Field(default_factory=list)
    total: int


class AssessmentFormQuestion(BaseModel):
    id: str
    node_ref: str
    prompt: str
    options: dict[str, str] = Field(default_factory=dict)


class AssessmentFormNode(BaseModel):
    ref: str
    title: str
    prerequisites: list[str] = Field(default_factory=list)


class AssessmentFormResponse(BaseModel):
    course_id: str
    course_title: str
    nodes: list[AssessmentFormNode] = Field(default_factory=list)
    questions: list[AssessmentFormQuestion] = Field(default_factory=list)


class ProgressNodeView(BaseModel):
    """一个知识点的当前状态；sources 是给它背书的事实，供界面展开。"""

    node_ref: str
    title: str | None = None
    level: str
    evidence_count: int = 0
    updated_at: str | None = None
    sources: list[str] = Field(default_factory=list)
    step_status: str | None = None
    assessment_level: str | None = None
    hint_count: int = 0
    failed_count: int = 0
    submission_count: int = 0


class ProgressResponse(BaseModel):
    turn_id: str
    nodes: list[ProgressNodeView] = Field(default_factory=list)
    total: int


class PathActionView(BaseModel):
    node_ref: str
    title: str | None = None
    action: str
    level: str
    reason: str


class PathAdjustmentView(BaseModel):
    adjustment_id: str
    turn_id: str
    version: int
    state: str
    actions: list[PathActionView] = Field(default_factory=list)
    preference_snapshot: dict[str, str | int]
    created_at: str
    decided_at: str | None = None
    note: str | None = None


class PathAdjustmentListResponse(BaseModel):
    items: list[PathAdjustmentView] = Field(default_factory=list)
    total: int


class PathDecisionRequest(BaseModel):
    note: str | None = Field(default=None, max_length=500)


class PathChangeView(BaseModel):
    node_ref: str
    title: str | None = None
    from_action: str | None = None
    to_action: str | None = None
    change: str
    from_reason: str | None = None
    to_reason: str | None = None


class PathLevelChangeView(BaseModel):
    """证据漂移：判定依据变了（不是教师改判）。"""

    node_ref: str
    from_level: str | None = None
    to_level: str | None = None


class PathDiffResponse(BaseModel):
    turn_id: str
    from_version: int
    to_version: int
    changes: list[PathChangeView] = Field(default_factory=list)
    level_changes: list[PathLevelChangeView] = Field(default_factory=list)
    changed_count: int


class KnowledgeMapNodeView(BaseModel):
    node_ref: str
    title: str
    level: str
    prerequisites: list[str] = Field(default_factory=list)
    depth: int = Field(ge=0)
    last_event_at: str | None = None


class KnowledgeMapEdgeView(BaseModel):
    from_node: str
    to_node: str


class KnowledgeMapResponse(BaseModel):
    course_id: str
    course_title: str
    nodes: list[KnowledgeMapNodeView] = Field(default_factory=list)
    edges: list[KnowledgeMapEdgeView] = Field(default_factory=list)
    total: int


class TrendPointView(BaseModel):
    day: str
    hints: int = Field(ge=0)
    failed: int = Field(ge=0)
    completed: int = Field(ge=0)
    submissions: int = Field(ge=0)
    rejected: int = Field(ge=0)


class TrendTotalsView(BaseModel):
    hints: int = Field(ge=0)
    failed: int = Field(ge=0)
    completed: int = Field(ge=0)
    submissions: int = Field(ge=0)
    rejected: int = Field(ge=0)


class TrendResponse(BaseModel):
    turn_id: str
    days: int = Field(ge=1, le=60)
    start_day: str
    end_day: str
    points: list[TrendPointView] = Field(default_factory=list)
    totals: TrendTotalsView


class StudentReportView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    student_id: str
    display_name: str
    turns: int = Field(ge=0)
    completed: int = Field(ge=0)
    hints: int = Field(ge=0)
    failed: int = Field(ge=0)
    rejected: int = Field(ge=0)
    submissions: int = Field(ge=0)
    assessments: int = Field(ge=0)
    last_activity: str | None = None
    previous_completed: int = Field(default=0, ge=0)
    previous_hints: int = Field(default=0, ge=0)


class NodeReportView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    node_ref: str
    title: str
    hints: int = Field(ge=0)
    failed: int = Field(ge=0)
    completed: int = Field(ge=0)
    rejected: int = Field(ge=0)
    submissions: int = Field(ge=0)


class ClassReportResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    class_id: str
    days: int = Field(ge=1, le=30)
    start_date: str
    end_date: str
    student_count: int = Field(ge=0)
    active_students: int = Field(ge=0)
    turns: int = Field(ge=0)
    completed: int = Field(ge=0)
    hints: int = Field(ge=0)
    failed: int = Field(ge=0)
    rejected: int = Field(ge=0)
    submissions: int = Field(ge=0)
    assessments: int = Field(ge=0)
    degraded_evaluations: int = Field(ge=0)
    confirmed_evaluations: int = Field(ge=0)
    mean_abs_diff: float | None = None
    hit_rate: float | None = None
    students: list[StudentReportView] = Field(default_factory=list)
    previous_start_date: str = ""
    previous_end_date: str = ""
    previous_turns: int = Field(default=0, ge=0)
    previous_completed: int = Field(default=0, ge=0)
    previous_hints: int = Field(default=0, ge=0)
    previous_failed: int = Field(default=0, ge=0)
    previous_submissions: int = Field(default=0, ge=0)
    nodes: list[NodeReportView] = Field(default_factory=list)


class CopilotFocusStudent(BaseModel):
    model_config = ConfigDict(extra="forbid")

    display_name: str
    reason: str = ""


class CopilotFocusNode(BaseModel):
    model_config = ConfigDict(extra="forbid")

    node_ref: str
    title: str = ""
    reason: str = ""


class ClassReportAIAnalysisResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    class_id: str
    days: int = Field(ge=1, le=30)
    source: Literal["model", "rule"]
    model_id: str = ""
    summary: str
    findings: list[str] = Field(default_factory=list)
    actions: list[str] = Field(default_factory=list)
    focus_students: list[CopilotFocusStudent] = Field(default_factory=list)
    focus_nodes: list[CopilotFocusNode] = Field(default_factory=list)
    generated_at: str


class InterventionHintLevel(BaseModel):
    model_config = ConfigDict(extra="forbid")

    level: int = Field(ge=0)
    count: int = Field(ge=0)


class InterventionStatusCount(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: str
    count: int = Field(ge=0)


class InterventionStudent(BaseModel):
    model_config = ConfigDict(extra="forbid")

    student_id: str
    display_name: str
    status: str
    hints: int = Field(ge=0)


class InterventionAIResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    class_id: str
    node_ref: str
    title: str
    source: Literal["model", "rule"]
    model_id: str = ""
    summary: str
    hint_levels: list[InterventionHintLevel] = Field(default_factory=list)
    status_counts: list[InterventionStatusCount] = Field(default_factory=list)
    student_count: int = Field(ge=0)
    students: list[InterventionStudent] = Field(default_factory=list)
    actions: list[str] = Field(default_factory=list)
    generated_at: str


class LessonDraftResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    class_id: str
    topic: str
    source: Literal["model", "rule"]
    model_id: str = ""
    class_summary: str
    objectives: list[str] = Field(default_factory=list)
    key_points: list[str] = Field(default_factory=list)
    questions: list[str] = Field(default_factory=list)
    differentiation: list[str] = Field(default_factory=list)
    exit_ticket: str = ""
    evidence: str = ""
    generated_at: str


class MatrixNodeView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    node_ref: str
    title: str


class MatrixCellView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    node_ref: str
    hints: int = Field(ge=0)
    failed: int = Field(ge=0)
    completed: int = Field(ge=0)
    submissions: int = Field(ge=0)


class MatrixStudentView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    student_id: str
    display_name: str
    cells: list[MatrixCellView] = Field(default_factory=list)


class ClassMatrixResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    class_id: str
    days: int = Field(ge=1, le=30)
    start_date: str
    end_date: str
    nodes: list[MatrixNodeView] = Field(default_factory=list)
    students: list[MatrixStudentView] = Field(default_factory=list)


class HabitFactor(BaseModel):
    model_config = ConfigDict(extra="forbid")

    key: str
    label: str
    value: str
    confidence: float = Field(ge=0, le=1)
    evidence: list[str]
    suggestion: str


class HabitAnalysisRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    text: str = Field(min_length=10, max_length=1000)


class HabitAnalysisResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    text: str
    factors: list[HabitFactor]
    summary: str
    source: str


class UserPreferencesUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    explanation_style: Literal["examples_first", "step_by_step", "concise"]
    session_minutes: Literal[15, 30, 45]
    learning_goal: str = Field(max_length=500)
    habit_text: str = Field(default="", max_length=1000)
    habit_factors: list[HabitFactor] = Field(default_factory=list, max_length=6)


class UserPreferencesResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    explanation_style: Literal["examples_first", "step_by_step", "concise"]
    session_minutes: Literal[15, 30, 45]
    learning_goal: str = Field(max_length=500)
    habit_text: str
    habit_factors: list[HabitFactor]
    updated_at: str | None


class MasteryCriterionView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    type: str
    prompt: str
    options: dict[str, str] | None = None


class MasteryStateResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    turn_id: str
    order_no: int
    node_ref: str
    node_title: str
    configured: bool
    status: str
    can_complete: bool
    criteria: list[MasteryCriterionView]
    latest: dict[str, Any] | None = None


class MasteryCheckRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    answers: dict[str, str]
