from __future__ import annotations

from datetime import datetime, timezone

import pytest

from api import db as api_db
from api.preferences import UserPreferences
from api.preferences_service import (
    PreferenceError,
    PreferenceErrorCode,
    get_preferences,
    reset_preferences,
    update_preferences,
)


def test_update_preferences_normalizes_goal_and_uses_utc_time(auth_db) -> None:
    conn = api_db.get_connection()
    try:
        saved = update_preferences(
            conn,
            user_id="usr-s11",
            explanation_style="examples_first",
            session_minutes=30,
            learning_goal="  学会二次函数  ",
            now=datetime(2026, 12, 5, 8, tzinfo=timezone.utc),
        )
        conn.commit()
    finally:
        conn.close()

    assert saved == UserPreferences(
        user_id="usr-s11",
        explanation_style="examples_first",
        session_minutes=30,
        learning_goal="学会二次函数",
        updated_at="2026-12-05T08:00:00+00:00",
    )


@pytest.mark.parametrize(
    ("field", "value", "code"),
    [
        ("explanation_style", "infer_personality", PreferenceErrorCode.INVALID_EXPLANATION_STYLE),
        ("session_minutes", 20, PreferenceErrorCode.INVALID_SESSION_MINUTES),
        ("session_minutes", True, PreferenceErrorCode.INVALID_SESSION_MINUTES),
        ("learning_goal", "x" * 501, PreferenceErrorCode.INVALID_LEARNING_GOAL),
    ],
)
def test_update_preferences_rejects_invalid_values(auth_db, field, value, code) -> None:
    values = {
        "explanation_style": "step_by_step",
        "session_minutes": 15,
        "learning_goal": "",
    }
    values[field] = value
    conn = api_db.get_connection()
    try:
        with pytest.raises(PreferenceError) as error:
            update_preferences(conn, user_id="usr-s11", **values)
        assert error.value.code == code
        assert get_preferences(conn, "usr-s11") == UserPreferences(user_id="usr-s11")
    finally:
        conn.close()


def test_reset_preferences_restores_defaults(auth_db) -> None:
    conn = api_db.get_connection()
    try:
        update_preferences(
            conn,
            user_id="usr-s11",
            explanation_style="concise",
            session_minutes=45,
            learning_goal="复习",
        )
        conn.commit()
        assert reset_preferences(conn, "usr-s11") is True
        conn.commit()
        assert get_preferences(conn, "usr-s11") == UserPreferences(user_id="usr-s11")
    finally:
        conn.close()
