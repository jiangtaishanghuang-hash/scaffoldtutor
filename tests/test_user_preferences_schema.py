from __future__ import annotations

import sqlite3

import pytest

from api import db as api_db


def test_user_preferences_table_is_created_for_existing_database(auth_db) -> None:
    """Schema initialization adds the table to an existing application DB."""
    assert api_db.init_db() is True

    conn = api_db.get_connection()
    try:
        columns = {
            str(row["name"])
            for row in conn.execute("PRAGMA table_info(user_preferences)").fetchall()
        }
        assert columns == {
            "user_id",
            "explanation_style",
            "session_minutes",
            "learning_goal",
            "habit_text",
            "habit_factors",
            "updated_at",
        }

        conn.execute(
            "INSERT INTO user_preferences(user_id, updated_at) VALUES(?, ?)",
            ("usr-s11", "2026-12-05T00:00:00+00:00"),
        )
        row = conn.execute(
            "SELECT explanation_style, session_minutes, learning_goal, habit_text, habit_factors "
            "FROM user_preferences WHERE user_id = ?",
            ("usr-s11",),
        ).fetchone()
        assert tuple(row) == ("step_by_step", 15, "", "", "[]")
    finally:
        conn.close()


def test_user_preferences_reject_invalid_values(auth_db) -> None:
    conn = api_db.get_connection()
    try:
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(
                "INSERT INTO user_preferences(user_id, explanation_style, updated_at) "
                "VALUES(?, ?, ?)",
                ("usr-s11", "diagnose_personality", "2026-12-05T00:00:00+00:00"),
            )
        conn.rollback()

        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(
                "INSERT INTO user_preferences(user_id, session_minutes, updated_at) "
                "VALUES(?, ?, ?)",
                ("usr-s11", 20, "2026-12-05T00:00:00+00:00"),
            )
    finally:
        conn.close()


def test_user_preferences_table_creation_is_idempotent(auth_db) -> None:
    assert api_db.init_db() is True
    assert api_db.init_db() is True

    conn = api_db.get_connection()
    try:
        count = conn.execute(
            "SELECT COUNT(*) FROM sqlite_master "
            "WHERE type = 'table' AND name = 'user_preferences'"
        ).fetchone()[0]
        assert count == 1
    finally:
        conn.close()
