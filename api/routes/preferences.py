"""Student-owned explicit learning preferences."""

from __future__ import annotations

import sqlite3

from fastapi import APIRouter, Depends

from api.auth.dependencies import require_student
from api.auth.models import Principal
from api.db import get_connection
from api.habit_analyzer import analyze_habits
from api.errors import ApiError
from api.preferences import UserPreferences
from api.preferences_service import (
    PreferenceError,
    get_preferences,
    reset_preferences,
    update_preferences,
)
from api.schemas import (
    HabitAnalysisRequest,
    HabitAnalysisResponse,
    UserPreferencesResponse,
    UserPreferencesUpdateRequest,
)

router = APIRouter(prefix="/api/preferences", tags=["preferences"])


def _response(preferences: UserPreferences) -> UserPreferencesResponse:
    return UserPreferencesResponse(
        explanation_style=preferences.explanation_style,
        session_minutes=preferences.session_minutes,
        learning_goal=preferences.learning_goal,
        habit_text=preferences.habit_text,
        habit_factors=[dict(item) for item in preferences.habit_factors],
        updated_at=preferences.updated_at,
    )


def _raise_preference_error(exc: PreferenceError) -> ApiError:
    return ApiError(422, str(exc.code), str(exc))


@router.get("", response_model=UserPreferencesResponse)
def read_preferences(
    principal: Principal = Depends(require_student),
) -> UserPreferencesResponse:
    conn = get_connection()
    try:
        return _response(get_preferences(conn, principal.user_id))
    except sqlite3.Error as exc:
        raise ApiError(503, "STORAGE_UNAVAILABLE", "preferences unavailable") from exc
    finally:
        conn.close()


@router.put("", response_model=UserPreferencesResponse)
def write_preferences(
    payload: UserPreferencesUpdateRequest,
    principal: Principal = Depends(require_student),
) -> UserPreferencesResponse:
    conn = get_connection()
    try:
        with conn:
            saved = update_preferences(
                conn,
                user_id=principal.user_id,
                explanation_style=payload.explanation_style,
                session_minutes=payload.session_minutes,
                learning_goal=payload.learning_goal,
                habit_text=payload.habit_text,
                habit_factors=[item.model_dump() for item in payload.habit_factors],
            )
        return _response(saved)
    except PreferenceError as exc:
        raise _raise_preference_error(exc) from exc
    except sqlite3.Error as exc:
        raise ApiError(503, "STORAGE_UNAVAILABLE", "preferences unavailable") from exc
    finally:
        conn.close()


@router.post("/analyze", response_model=HabitAnalysisResponse)
def analyze_habits_route(
    payload: HabitAnalysisRequest,
    principal: Principal = Depends(require_student),
) -> HabitAnalysisResponse:
    """Recognize behavioural factors from the student's own description.

    The endpoint is intentionally read-only: it returns factors for the student
    to review, not a permanent label. No text is written until the student
    explicitly saves preferences.
    """
    del principal
    result = analyze_habits(payload.text)
    return HabitAnalysisResponse(text=payload.text.strip(), **result)


@router.delete("", response_model=UserPreferencesResponse)
def clear_preferences(
    principal: Principal = Depends(require_student),
) -> UserPreferencesResponse:
    conn = get_connection()
    try:
        with conn:
            reset_preferences(conn, principal.user_id)
            defaults = get_preferences(conn, principal.user_id)
        return _response(defaults)
    except sqlite3.Error as exc:
        raise ApiError(503, "STORAGE_UNAVAILABLE", "preferences unavailable") from exc
    finally:
        conn.close()
