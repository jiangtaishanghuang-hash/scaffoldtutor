"""演示数据注入的公共工具。

只写入带 ``inj-`` 前缀的班级/账号/回合，重复执行会先清掉自己的旧数据，
不会碰 seed_demo_data() 的 teacher1/student1 基线。
"""
from __future__ import annotations

import hashlib
import json
import os
import sqlite3
import sys
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Iterable

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

PREFIX = "inj-"
DEFAULT_PASSWORD = "demo-pass-123"

NODES = (
    ("kp-2.1", "二次函数图像与开口方向"),
    ("kp-2.2", "顶点坐标与对称轴"),
    ("kp-2.3", "二次函数最值"),
    ("kp-2.4", "二次函数与方程"),
    ("kp-2.5", "二次函数应用题"),
)

CLASS_SPECS = (
    ("inj-cls-1", "高一（1）班", "inj-t1", "陈老师", "demo_t1"),
    ("inj-cls-2", "高一（2）班", "inj-t2", "林老师", "demo_t2"),
    ("inj-cls-3", "高二（1）班", "inj-t3", "周老师", "demo_t3"),
)

STUDENTS_PER_CLASS = (8, 7, 6)


@dataclass(frozen=True)
class Student:
    user_id: str
    username: str
    display_name: str
    class_id: str
    teacher_id: str
    index: int


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


def iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).isoformat()


def open_db(path: str | Path) -> sqlite3.Connection:
    db = Path(path)
    db.parent.mkdir(parents=True, exist_ok=True)
    os.environ["DB_PATH"] = str(db)
    from api.db import init_db

    if not init_db():
        raise SystemExit(f"数据库初始化失败：{db}")
    conn = sqlite3.connect(db)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = OFF")
    return conn


def clear_turns(conn: sqlite3.Connection, turn_like: str = "inj-turn-%") -> int:
    """清掉指定 turn_id 前缀的回合及其附属行，不动账号/班级。"""
    turn_rows = conn.execute(
        "SELECT turn_id FROM turns WHERE turn_id LIKE ?", (turn_like,)
    ).fetchall()
    turn_ids = [row[0] for row in turn_rows]
    if not turn_ids:
        return 0
    marks = ",".join("?" for _ in turn_ids)
    for table in (
        "events",
        "submissions",
        "evaluations",
        "mastery_checks",
        "assessments",
        "gates",
        "plan_versions",
        "steps",
    ):
        conn.execute(f"DELETE FROM {table} WHERE turn_id IN ({marks})", turn_ids)
    conn.execute(f"DELETE FROM turns WHERE turn_id IN ({marks})", turn_ids)
    return len(turn_ids)


def reset_injected(conn: sqlite3.Connection) -> None:
    """只清掉本脚本自己的数据，保留 teacher1/student1。"""
    clear_turns(conn)
    conn.execute("DELETE FROM user_preferences WHERE user_id LIKE ?", (PREFIX + "%",))
    conn.execute("DELETE FROM accounts WHERE user_id LIKE ?", (PREFIX + "%",))
    conn.execute("DELETE FROM classes WHERE class_id LIKE ?", (PREFIX + "%",))


def password_digest() -> str:
    from api.auth.password import hash_password

    return hash_password(os.environ.get("AUTH_SEED_PASSWORD") or DEFAULT_PASSWORD)


def student_list() -> list[Student]:
    students: list[Student] = []
    n = 0
    for class_id, _class_name, teacher_id, _teacher_name, _username in CLASS_SPECS:
        count = STUDENTS_PER_CLASS[n]
        for i in range(1, count + 1):
            seq = n * 100 + i
            students.append(
                Student(
                    user_id=f"inj-s{seq:03d}",
                    username=f"demo_s{seq:03d}",
                    display_name=f"演示学生 {seq:03d}",
                    class_id=class_id,
                    teacher_id=teacher_id,
                    index=seq,
                )
            )
        n += 1
    return students


def teacher_for_class(class_id: str) -> str:
    for cid, _name, teacher_id, _teacher_name, _username in CLASS_SPECS:
        if cid == class_id:
            return teacher_id
    raise KeyError(class_id)


def seed_accounts(conn: sqlite3.Connection) -> dict[str, int]:
    digest = password_digest()
    created = {"classes": 0, "teachers": 0, "students": 0, "preferences": 0}
    for class_id, class_name, teacher_id, teacher_name, username in CLASS_SPECS:
        conn.execute(
            "INSERT OR REPLACE INTO classes (class_id, name, teacher_id, created_at) "
            "VALUES (?, ?, ?, ?)",
            (class_id, class_name, teacher_id, iso(now_utc())),
        )
        created["classes"] += 1
        conn.execute(
            "INSERT OR REPLACE INTO accounts "
            "(user_id, username, display_name, role, class_id, password_digest, session_epoch, created_at) "
            "VALUES (?, ?, ?, 'teacher', ?, ?, 0, ?)",
            (teacher_id, username, teacher_name, class_id, digest, iso(now_utc())),
        )
        created["teachers"] += 1

    for s in student_list():
        conn.execute(
            "INSERT OR REPLACE INTO accounts "
            "(user_id, username, display_name, role, class_id, password_digest, session_epoch, created_at) "
            "VALUES (?, ?, ?, 'student', ?, ?, 0, ?)",
            (s.user_id, s.username, s.display_name, s.class_id, digest, iso(now_utc())),
        )
        created["students"] += 1
        # 每个学生一套不同的偏好，便于前端展示“识别结果”
        styles = ("examples_first", "step_by_step", "concise")
        style = styles[s.index % 3]
        minutes = (15, 30, 45)[s.index % 3]
        factors = [
            {"key": "pace", "label": "学习节奏", "value": ("稳扎稳打", "中等节奏", "快节奏")[s.index % 3], "confidence": 45 + (s.index % 4) * 10, "basis": "按自己的节奏推进"},
            {"key": "structure", "label": "讲解结构", "value": ("先定义后例子", "例子先行", "先结论后展开")[s.index % 3], "confidence": 55 + (s.index % 3) * 10, "basis": style},
            {"key": "focus", "label": "专注时长", "value": "短时段" if minutes == 15 else ("中时段" if minutes == 30 else "长时段"), "confidence": 60, "basis": f"单次 {minutes} 分钟"},
            {"key": "feedback", "label": "反馈需求", "value": ("即时确认", "阶段总结", "先做后评")[s.index % 3], "confidence": 65, "basis": "做完马上知道对不对"},
            {"key": "difficulty", "label": "难度偏好", "value": ("循序渐进", "先易后难", "挑战优先")[s.index % 3], "confidence": 50, "basis": "从基础开始"},
            {"key": "support", "label": "求助方式", "value": ("独立完成", "先提示后讲解", "先看示例")[s.index % 3], "confidence": 60, "basis": "卡住时先给一点提示"},
        ]
        conn.execute(
            "INSERT OR REPLACE INTO user_preferences "
            "(user_id, explanation_style, session_minutes, learning_goal, habit_text, habit_factors, updated_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            (
                s.user_id,
                style,
                minutes,
                ("矩阵", "二次函数", "概率初步")[s.index % 3],
                "我看例题能看懂，但自己一动笔就卡；做题容易走神，最好分段学。",
                json.dumps(factors, ensure_ascii=False),
                iso(now_utc()),
            ),
        )
        created["preferences"] += 1
    return created
