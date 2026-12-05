from __future__ import annotations

import sqlite3

import pytest

from api import db as api_db
from api.preferences import (
    UserPreferences,
    get_preferences,
    reset_preferences,
    save_preferences,
)


def test_get_preferences_returns_defaults_without_inserting_row(auth_db) -> None:
    conn = api_db.get_connection()
    try:
        preferences = get_preferences(conn, "usr-s11")
        count = conn.execute(
            "SELECT COUNT(*) FROM user_preferences WHERE user_id = ?", ("usr-s11",)
        ).fetchone()[0]
    finally:
        conn.close()

    assert preferences == UserPreferences(user_id="usr-s11")
    assert count == 0


def test_save_preferences_round_trips_and_is_scoped_by_user(auth_db) -> None:
    conn = api_db.get_connection()
    try:
        saved = save_preferences(
            conn,
            UserPreferences(
                user_id="usr-s11",
                explanation_style="examples_first",
                session_minutes=30,
                learning_goal="掌握二次函数图像",
                updated_at="2026-12-05T01:00:00+00:00",
            ),
        )
        conn.commit()
        other = get_preferences(conn, "usr-s12")
    finally:
        conn.close()

    assert saved.user_id == "usr-s11"
    assert saved.explanation_style == "examples_first"
    assert saved.session_minutes == 30
    assert saved.learning_goal == "掌握二次函数图像"
    assert other == UserPreferences(user_id="usr-s12")


def test_save_preferences_replaces_full_row(auth_db) -> None:
    conn = api_db.get_connection()
    try:
        save_preferences(
            conn,
            UserPreferences(
                user_id="usr-s11",
                explanation_style="examples_first",
                session_minutes=45,
                learning_goal="先学例题",
                updated_at="2026-12-05T01:00:00+00:00",
            ),
        )
        saved = save_preferences(
            conn,
            UserPreferences(
                user_id="usr-s11",
                explanation_style="concise",
                session_minutes=15,
                learning_goal="",
                updated_at="2026-12-05T02:00:00+00:00",
            ),
        )
        conn.commit()
    finally:
        conn.close()

    assert saved.explanation_style == "concise"
    assert saved.session_minutes == 15
    assert saved.learning_goal == ""
    assert saved.updated_at == "2026-12-05T02:00:00+00:00"


def test_reset_preferences_is_idempotent_and_defaults_return(auth_db) -> None:
    conn = api_db.get_connection()
    try:
        save_preferences(
            conn,
            UserPreferences(
                user_id="usr-s11",
                explanation_style="concise",
                updated_at="2026-12-05T01:00:00+00:00",
            ),
        )
        conn.commit()
        assert reset_preferences(conn, "usr-s11") is True
        conn.commit()
        assert reset_preferences(conn, "usr-s11") is False
        conn.commit()
        reset_value = get_preferences(conn, "usr-s11")
    finally:
        conn.close()

    assert reset_value == UserPreferences(user_id="usr-s11")


def test_store_rejects_unknown_account_and_database_invalid_values(auth_db) -> None:
    conn = api_db.get_connection()
    try:
        with pytest.raises(sqlite3.IntegrityError):
            save_preferences(
                conn,
                UserPreferences(
                    user_id="missing-student",
                    updated_at="2026-12-05T01:00:00+00:00",
                ),
            )
        conn.rollback()

        with pytest.raises(sqlite3.IntegrityError):
            save_preferences(
                conn,
                UserPreferences(
                    user_id="usr-s11",
                    explanation_style="infer_personality",
                    updated_at="2026-12-05T01:00:00+00:00",
                ),
            )
    finally:
        conn.close()
