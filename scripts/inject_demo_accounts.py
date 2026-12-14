#!/usr/bin/env python
"""注入教师班级 + 学生账号 + 学习偏好（教师端班级管理、学生端“我的”）。

用法：
  python scripts/inject_demo_accounts.py --db .pytmp/demo-inject.db
  python scripts/inject_demo_accounts.py --db .pytmp/demo-inject.db --reset
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts.demo_inject.common import (  # noqa: E402
    DEFAULT_PASSWORD,
    open_db,
    reset_injected,
    seed_accounts,
)


def main() -> int:
    parser = argparse.ArgumentParser(description="注入演示班级/教师/学生/偏好")
    parser.add_argument("--db", default=".pytmp/demo-inject.db", help="SQLite 数据库路径")
    parser.add_argument("--reset", action="store_true", help="先清理 inj- 前缀的旧演示数据")
    args = parser.parse_args()

    conn = open_db(args.db)
    try:
        if args.reset:
            reset_injected(conn)
        created = seed_accounts(conn)
        conn.commit()
        print(
            "账号/班级注入完成："
            f" classes={created['classes']} teachers={created['teachers']}"
            f" students={created['students']} preferences={created['preferences']}"
        )
        print(f"演示密码：{DEFAULT_PASSWORD}（可用 AUTH_SEED_PASSWORD 覆盖）")
        print("教师账号：demo_t1 / demo_t2 / demo_t3；学生账号：demo_s101 …")
    finally:
        conn.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
