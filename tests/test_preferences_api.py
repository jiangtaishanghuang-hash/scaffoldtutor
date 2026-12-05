from __future__ import annotations

import pytest
from pydantic import ValidationError

from api.auth.dependencies import require_student
from api.auth.models import Principal, Role
from api.errors import ApiError
from api.routes.preferences import (
    clear_preferences,
    read_preferences,
    write_preferences,
)
from api.schemas import UserPreferencesUpdateRequest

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
    assert updated.updated_at is not None
    assert read_preferences(principal=STUDENT) == updated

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
