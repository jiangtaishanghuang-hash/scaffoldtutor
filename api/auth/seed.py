from __future__ import annotations

import logging
import sqlite3
from datetime import datetime, timezone

from api.auth.config import load_auth_config
from api.auth.password import hash_password
from api.db import get_connection

logger = logging.getLogger("api.auth.seed")

CLASS_ROWS = (
    ("cls-c1", "一班", "usr-t1"),
    ("cls-c2", "二班", "usr-t2"),
)

ACCOUNT_ROWS = (
    ("usr-t1", "teacher1", "教师一", "teacher", "cls-c1"),
    ("usr-t2", "teacher2", "教师二", "teacher", "cls-c2"),
    ("usr-s11", "student1", "学生一", "student", "cls-c1"),
    ("usr-s12", "student2", "学生二", "student", "cls-c1"),
    ("usr-s21", "student3", "学生三", "student", "cls-c2"),
    ("usr-s22", "student4", "学生四", "student", "cls-c2"),
)


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _empty() -> dict[str, int]:
    return {"classes": 0, "accounts": 0}


def _check_consistency(conn: sqlite3.Connection) -> None:
    class_count = conn.execute("SELECT COUNT(*) FROM classes").fetchone()[0]
    teacher_count = conn.execute(
        "SELECT COUNT(*) FROM accounts WHERE role = 'teacher'"
    ).fetchone()[0]
    missing_class = conn.execute(
        "SELECT COUNT(*) FROM accounts a "
        "LEFT JOIN classes c ON c.class_id = a.class_id "
        "WHERE c.class_id IS NULL"
    ).fetchone()[0]
    if class_count != 2 or teacher_count != 2 or missing_class:
        logger.error(
            "seed consistency check failed: classes=%s teachers=%s missing_class=%s",
            class_count,
            teacher_count,
            missing_class,
        )
        return
    rows = conn.execute(
        "SELECT class_id, COUNT(*) FROM accounts "
        "WHERE role = 'student' GROUP BY class_id"
    ).fetchall()
    for row in rows:
        if int(row[1]) < 2:
            logger.error(
                "seed consistency check failed: class %s has %s students",
                row[0],
                row[1],
            )


def seed_demo_data() -> dict[str, int]:
    config = load_auth_config()
    if not config.seed_enabled:
        return _empty()
    if not config.seed_password:
        logger.error("seed skipped: AUTH_SEED_PASSWORD is not configured")
        return _empty()

    now = _now()
    created = _empty()
    try:
        conn = get_connection()
        try:
            with conn:
                for class_id, name, teacher_id in CLASS_ROWS:
                    cursor = conn.execute(
                        "INSERT OR IGNORE INTO classes "
                        "(class_id, name, teacher_id, created_at) "
                        "VALUES (?, ?, ?, ?)",
                        (class_id, name, teacher_id, now),
                    )
                    created["classes"] += cursor.rowcount

                for user_id, username, display_name, role, class_id in ACCOUNT_ROWS:
                    digest = hash_password(config.seed_password)
                    cursor = conn.execute(
                        "INSERT OR IGNORE INTO accounts "
                        "(user_id, username, display_name, role, class_id, "
                        "password_digest, session_epoch, created_at) "
                        "VALUES (?, ?, ?, ?, ?, ?, 0, ?)",
                        (
                            user_id,
                            username,
                            display_name,
                            role,
                            class_id,
                            digest,
                            now,
                        ),
                    )
                    created["accounts"] += cursor.rowcount
            _check_consistency(conn)
        finally:
            conn.close()
    except sqlite3.Error as exc:
        logger.error("seed failed: %s", exc)
        return _empty()

    if created["classes"] or created["accounts"]:
        logger.info(
            "seed applied: classes=%s accounts=%s",
            created["classes"],
            created["accounts"],
        )
    return created