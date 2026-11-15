from __future__ import annotations

import sqlite3

from api.auth.errors import storage_unavailable
from api.auth.models import AccountRecord, ClassRecord, Role, StudentBrief
from api.db import get_connection

_ACCOUNT_COLUMNS = (
    "a.user_id, a.username, a.display_name, a.role, a.class_id, "
    "a.password_digest, a.session_epoch, a.created_at"
)


def _to_account(row: sqlite3.Row) -> AccountRecord:
    return AccountRecord(
        user_id=row["user_id"],
        username=row["username"],
        display_name=row["display_name"],
        role=Role(row["role"]),
        class_id=row["class_id"],
        password_digest=row["password_digest"],
        session_epoch=int(row["session_epoch"]),
        created_at=row["created_at"],
    )


def get_account_by_username(username: str) -> AccountRecord | None:
    try:
        conn = get_connection()
        try:
            row = conn.execute(
                f"SELECT {_ACCOUNT_COLUMNS}, c.class_id AS joined_class_id "
                "FROM accounts a LEFT JOIN classes c ON c.class_id = a.class_id "
                "WHERE a.username = ?",
                (username,),
            ).fetchone()
        finally:
            conn.close()
    except sqlite3.Error as exc:
        raise storage_unavailable() from exc

    if row is None or row["joined_class_id"] is None:
        return None
    return _to_account(row)


def get_principal_row(user_id: str) -> tuple[AccountRecord, str] | None:
    try:
        conn = get_connection()
        try:
            row = conn.execute(
                f"SELECT {_ACCOUNT_COLUMNS}, c.name AS class_name "
                "FROM accounts a JOIN classes c ON c.class_id = a.class_id "
                "WHERE a.user_id = ?",
                (user_id,),
            ).fetchone()
        finally:
            conn.close()
    except sqlite3.Error as exc:
        raise storage_unavailable() from exc

    if row is None:
        return None
    return _to_account(row), str(row["class_name"])


def list_classes_by_teacher(teacher_id: str) -> list[ClassRecord]:
    try:
        conn = get_connection()
        try:
            rows = conn.execute(
                "SELECT class_id, name, teacher_id FROM classes "
                "WHERE teacher_id = ? ORDER BY class_id",
                (teacher_id,),
            ).fetchall()
        finally:
            conn.close()
    except sqlite3.Error as exc:
        raise storage_unavailable() from exc

    return [
        ClassRecord(
            class_id=row["class_id"],
            name=row["name"],
            teacher_id=row["teacher_id"],
        )
        for row in rows
    ]


def get_class_for_teacher(class_id: str, teacher_id: str) -> ClassRecord | None:
    try:
        conn = get_connection()
        try:
            row = conn.execute(
                "SELECT class_id, name, teacher_id FROM classes "
                "WHERE class_id = ? AND teacher_id = ?",
                (class_id, teacher_id),
            ).fetchone()
        finally:
            conn.close()
    except sqlite3.Error as exc:
        raise storage_unavailable() from exc

    if row is None:
        return None
    return ClassRecord(
        class_id=row["class_id"],
        name=row["name"],
        teacher_id=row["teacher_id"],
    )


def list_students(class_id: str) -> list[StudentBrief]:
    try:
        conn = get_connection()
        try:
            rows = conn.execute(
                "SELECT user_id, username, display_name FROM accounts "
                "WHERE class_id = ? AND role = 'student' ORDER BY username",
                (class_id,),
            ).fetchall()
        finally:
            conn.close()
    except sqlite3.Error as exc:
        raise storage_unavailable() from exc

    return [
        StudentBrief(
            user_id=row["user_id"],
            username=row["username"],
            display_name=row["display_name"],
        )
        for row in rows
    ]


def bump_session_epoch(user_id: str) -> int:
    try:
        conn = get_connection()
        try:
            with conn:
                conn.execute(
                    "UPDATE accounts SET session_epoch = session_epoch + 1 "
                    "WHERE user_id = ?",
                    (user_id,),
                )
            row = conn.execute(
                "SELECT session_epoch FROM accounts WHERE user_id = ?",
                (user_id,),
            ).fetchone()
        finally:
            conn.close()
    except sqlite3.Error as exc:
        raise storage_unavailable() from exc

    return 0 if row is None else int(row["session_epoch"])


def table_exists(name: str) -> bool:
    try:
        conn = get_connection()
        try:
            row = conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?",
                (name,),
            ).fetchone()
        finally:
            conn.close()
    except sqlite3.Error as exc:
        raise storage_unavailable() from exc

    return row is not None