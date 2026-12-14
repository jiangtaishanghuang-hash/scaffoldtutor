#!/usr/bin/env python
"""一键注入完整演示数据：班级/账号/偏好 + 学习回合 + 热力图分布。"""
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
    student_list,
)
from scripts.demo_inject.learning import seed_heatmap_boost, seed_learning  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description="一键注入 ScaffoldTutor 演示数据")
    parser.add_argument("--db", default=".pytmp/demo-inject.db", help="SQLite 数据库路径")
    args = parser.parse_args()

    conn = open_db(args.db)
    try:
        reset_injected(conn)
        accounts = seed_accounts(conn)
        learning = seed_learning(conn, student_list())
        heat = seed_heatmap_boost(conn, student_list())
        conn.commit()
        print(
            "完整演示数据注入完成："
            f" classes={accounts['classes']} teachers={accounts['teachers']}"
            f" students={accounts['students']} preferences={accounts['preferences']}"
            f" turns={learning['turns']} steps={learning['steps']}"
            f" events={learning['events']} evaluations={learning['evaluations']}"
            f" heat_turns={heat}"
        )
        print(f"演示密码：{DEFAULT_PASSWORD}（可用 AUTH_SEED_PASSWORD 覆盖）")
    finally:
        conn.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
