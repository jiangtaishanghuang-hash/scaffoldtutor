"""Student-owned learning preference persistence.

This module is a storage layer only. Request validation and authorization belong
to the API/service layer; SQLite constraints remain the final data boundary.
"""

from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass, field

DEFAULT_EXPLANATION_STYLE = "step_by_step"
DEFAULT_SESSION_MINUTES = 15


@dataclass(frozen=True, slots=True)
class UserPreferences:
    user_id: str
    explanation_style: str = DEFAULT_EXPLANATION_STYLE
    session_minutes: int = DEFAULT_SESSION_MINUTES
    learning_goal: str = ""
    habit_text: str = ""
    habit_factors: tuple[dict[str, object], ...] = field(default_factory=tuple)
    updated_at: str | None = None


def get_preferences(conn: sqlite3.Connection, user_id: str) -> UserPreferences:
    """Load explicit preferences, returning defaults without creating a row."""
    row = conn.execute(
        "SELECT explanation_style, session_minutes, learning_goal, habit_text, habit_factors, updated_at "
        "FROM user_preferences WHERE user_id = ?",
        (user_id,),
    ).fetchone()
    if row is None:
        return UserPreferences(user_id=user_id)
    return UserPreferences(
        user_id=user_id,
        explanation_style=str(row["explanation_style"]),
        session_minutes=int(row["session_minutes"]),
        learning_goal=str(row["learning_goal"]),
        habit_text=str(row["habit_text"]),
        habit_factors=tuple(json.loads(str(row["habit_factors"]))),
        updated_at=str(row["updated_at"]),
    )


def save_preferences(
    conn: sqlite3.Connection, preferences: UserPreferences
) -> UserPreferences:
    """Insert or replace a user's full preference set.

    The caller owns transaction boundaries and should validate request values
    before constructing ``UserPreferences``. CHECK and FK constraints protect
    the database if a caller bypasses that validation.
    """
    if preferences.updated_at is None:
        raise ValueError("updated_at is required when saving preferences")
    conn.execute(
        "INSERT INTO user_preferences "
        "(user_id, explanation_style, session_minutes, learning_goal, habit_text, habit_factors, updated_at) "
        "VALUES (?, ?, ?, ?, ?, ?, ?) "
        "ON CONFLICT(user_id) DO UPDATE SET "
        "explanation_style = excluded.explanation_style, "
        "session_minutes = excluded.session_minutes, "
        "learning_goal = excluded.learning_goal, "
        "habit_text = excluded.habit_text, "
        "habit_factors = excluded.habit_factors, "
        "updated_at = excluded.updated_at",
        (
            preferences.user_id,
            preferences.explanation_style,
            preferences.session_minutes,
            preferences.learning_goal,
            preferences.habit_text,
            json.dumps(list(preferences.habit_factors), ensure_ascii=False),
            preferences.updated_at,
        ),
    )
    return get_preferences(conn, preferences.user_id)


def reset_preferences(conn: sqlite3.Connection, user_id: str) -> bool:
    """Delete an explicit preference row; defaults apply on the next read."""
    cursor = conn.execute(
        "DELETE FROM user_preferences WHERE user_id = ?", (user_id,)
    )
    return cursor.rowcount == 1
