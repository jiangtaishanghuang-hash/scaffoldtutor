#!/usr/bin/env python
"""注入学生端学习回合：计划、步骤、事件、提交物、已确认评价。

用于学生端“计划/周报/回放/我的”和教师端“计划审批/成果评价”的演示数据。
会先清掉 inj-turn-* 回合，保留账号、班级和偏好。
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts.demo_inject.common import clear_turns, open_db, student_list  # noqa: E402
from scripts.demo_inject.learning import seed_learning  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description="注入学生端学习回合与进度")
    parser.add_argument("--db", default=".pytmp/demo-inject.db", help="SQLite 数据库路径")
    args = parser.parse_args()

    conn = open_db(args.db)
    n = conn.execute(
        "SELECT COUNT(*) FROM accounts WHERE user_id LIKE 'inj-%' AND role='student'"
    ).fetchone()[0]
    if not n:
        conn.close()
        print("没有 inj- 学生账号：请先运行 scripts/inject_demo_accounts.py")
        return 2
    try:
        # 只清学习回合，保留 inj-turn-*-heat 的热力图回合
        cleared = 0
        for suffix in ("done", "running", "ready"):
            cleared += clear_turns(conn, f"inj-turn-%-{suffix}")
        created = seed_learning(conn, student_list())
        conn.commit()
        print(
            f"学习数据注入完成：cleared_turns={cleared}"
            f" turns={created['turns']} steps={created['steps']}"
            f" events={created['events']} submissions={created['submissions']}"
            f" evaluations={created['evaluations']}"
        )
    finally:
        conn.close()
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
