"""Validation and defaults for explicit student learning preferences."""

from __future__ import annotations

import sqlite3
from datetime import datetime, timezone
from enum import StrEnum

from api import preferences as store

ALLOWED_EXPLANATION_STYLES = frozenset(
    {"examples_first", "step_by_step", "concise"}
)
ALLOWED_SESSION_MINUTES = frozenset({15, 30, 45})
MAX_LEARNING_GOAL_LENGTH = 500


class PreferenceErrorCode(StrEnum):
    INVALID_EXPLANATION_STYLE = "INVALID_EXPLANATION_STYLE"
    INVALID_SESSION_MINUTES = "INVALID_SESSION_MINUTES"
    INVALID_LEARNING_GOAL = "INVALID_LEARNING_GOAL"


class PreferenceError(ValueError):
    def __init__(self, code: PreferenceErrorCode, message: str) -> None:
        self.code = code
        super().__init__(message)


def get_preferences(
    conn: sqlite3.Connection, user_id: str
) -> store.UserPreferences:
    return store.get_preferences(conn, user_id)


def update_preferences(
    conn: sqlite3.Connection,
    *,
    user_id: str,
    explanation_style: str,
    session_minutes: int,
    learning_goal: str,
    now: datetime | None = None,
) -> store.UserPreferences:
    if explanation_style not in ALLOWED_EXPLANATION_STYLES:
        raise PreferenceError(
            PreferenceErrorCode.INVALID_EXPLANATION_STYLE,
            "unsupported explanation style",
        )
    if (
        isinstance(session_minutes, bool)
        or session_minutes not in ALLOWED_SESSION_MINUTES
    ):
        raise PreferenceError(
            PreferenceErrorCode.INVALID_SESSION_MINUTES,
            "session minutes must be one of 15, 30, or 45",
        )
    if not isinstance(learning_goal, str):
        raise PreferenceError(
            PreferenceErrorCode.INVALID_LEARNING_GOAL,
            "learning goal must be text",
        )
    goal = learning_goal.strip()
    if len(goal) > MAX_LEARNING_GOAL_LENGTH:
        raise PreferenceError(
            PreferenceErrorCode.INVALID_LEARNING_GOAL,
            f"learning goal must be at most {MAX_LEARNING_GOAL_LENGTH} characters",
        )

    updated_at = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    return store.save_preferences(
        conn,
        store.UserPreferences(
            user_id=user_id,
            explanation_style=explanation_style,
            session_minutes=session_minutes,
            learning_goal=goal,
            updated_at=updated_at.isoformat(),
        ),
    )


def reset_preferences(conn: sqlite3.Connection, user_id: str) -> bool:
    return store.reset_preferences(conn, user_id)
