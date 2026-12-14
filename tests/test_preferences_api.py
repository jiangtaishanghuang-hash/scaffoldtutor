from __future__ import annotations

import pytest
from pydantic import ValidationError

from api.auth.dependencies import require_student
from api.auth.models import Principal, Role
from api.errors import ApiError
from api.routes.preferences import (
    analyze_habits_route,
    clear_preferences,
    read_preferences,
    write_preferences,
)
from api.schemas import HabitAnalysisRequest, UserPreferencesUpdateRequest

STUDENT = Principal(
    user_id="usr-s11",
    username="student1",
    display_name="学生一",
    role=Role.STUDENT,
    class_id="cls-c1",
    class_name="一班",
)

TEACHER = Principal(
    user_id="usr-t1",
    username="teacher1",
    display_name="教师一",
    role=Role.TEACHER,
    class_id="cls-c1",
    class_name="一班",
)


def test_student_can_read_update_and_reset_own_preferences(auth_db) -> None:
    initial = read_preferences(principal=STUDENT)
    assert initial.model_dump() == {
        "explanation_style": "step_by_step",
        "session_minutes": 15,
        "learning_goal": "",
        "habit_text": "",
        "habit_factors": [],
        "updated_at": None,
    }

    updated = write_preferences(
        UserPreferencesUpdateRequest(
            explanation_style="examples_first",
            session_minutes=30,
            learning_goal="掌握二次函数图像",
        ),
        principal=STUDENT,
    )
    assert updated.explanation_style == "examples_first"
    assert updated.session_minutes == 30
    assert updated.learning_goal == "掌握二次函数图像"
    assert updated.habit_text == ""
    assert updated.habit_factors == []
    assert updated.updated_at is not None

    analyzed = analyze_habits_route(
        HabitAnalysisRequest(text="我容易走神，最好 15 分钟一段，做完马上想知道对不对。"),
        principal=STUDENT,
    )
    saved = write_preferences(
        UserPreferencesUpdateRequest(
            explanation_style="examples_first",
            session_minutes=15,
            learning_goal="矩阵",
            habit_text="我容易走神，最好 15 分钟一段，做完马上想知道对不对。",
            habit_factors=analyzed.factors,
        ),
        principal=STUDENT,
    )
    assert saved.habit_text.startswith("我容易走神")
    assert len(saved.habit_factors) == 6
    assert saved.habit_factors[2].evidence
    assert read_preferences(principal=STUDENT) == saved

    reset = clear_preferences(principal=STUDENT)
    assert reset == initial


def test_teacher_is_rejected_by_student_preference_guard() -> None:
    with pytest.raises(ApiError) as error:
        require_student(TEACHER)
    assert error.value.status_code == 403


def test_invalid_or_extra_preference_fields_are_rejected(auth_db) -> None:
    with pytest.raises(ValidationError):
        UserPreferencesUpdateRequest(
            explanation_style="infer_personality",
            session_minutes=15,
            learning_goal="",
        )
    with pytest.raises(ValidationError):
        UserPreferencesUpdateRequest(
            explanation_style="step_by_step",
            session_minutes=15,
            learning_goal="",
            personality="introvert",
        )


def test_analyze_habits_returns_factors_and_evidence(auth_db) -> None:
    result = analyze_habits_route(
        HabitAnalysisRequest(
            text="我看例题能看懂，但自己一动笔就卡；做题容易走神，最好 15 分钟一段；卡住时希望先给一点提示，做完马上知道对不对，不要直接给答案。"
        ),
        principal=STUDENT,
    )
    assert result.source == "rules"
    assert len(result.factors) == 6
    by_key = {item.key: item for item in result.factors}
    assert by_key["structure"].value == "例子先行"
    assert by_key["attention"].value == "短时段"
    assert by_key["feedback"].value == "即时确认"
    assert by_key["attention"].evidence
