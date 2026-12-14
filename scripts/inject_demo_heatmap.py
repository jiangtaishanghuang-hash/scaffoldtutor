#!/usr/bin/env python
"""为教师端班级热力图补一组分布明显的数据。

每个演示学生一条“卡点热力演示”回合；kp-2.2 提示最多、kp-2.3 次之，
教师端班级热力图可直接看到深浅差异。
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts.demo_inject.common import clear_turns, open_db, student_list  # noqa: E402
from scripts.demo_inject.learning import seed_heatmap_boost  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description="注入教师端班级热力图分布")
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
        clear_turns(conn, "inj-turn-%-heat")
        added = seed_heatmap_boost(conn, student_list())
        conn.commit()
        print(f"热力图数据注入完成：heat_turns={added}")
    finally:
        conn.close()
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
