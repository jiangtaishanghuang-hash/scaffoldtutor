from __future__ import annotations

from dataclasses import dataclass, field

from assessments.enums import AssessmentLevel


@dataclass(frozen=True)
class QuestionResult:
    """单题判定结果：保留原始作答，摘要层只暴露级别与计数。"""

    question_id: str
    answer: str
    expected: str
    verdict: str  # correct / wrong / unknown


@dataclass(frozen=True)
class Judgement:
    """一个知识点的判定 + 支撑它的证据。"""

    node_ref: str
    level: AssessmentLevel
    correct: int
    total: int
    questions: tuple[QuestionResult, ...] = field(default_factory=tuple)


@dataclass(frozen=True)
class AssessmentRow:
    """一条落库的前测判定（每次提交按节点各一行）。"""

    assessment_id: str
    turn_id: str
    student_id: str
    node_ref: str
    level: AssessmentLevel
    correct_count: int
    total_count: int
    answers: dict[str, str] = field(default_factory=dict)
    created_at: str = ""
