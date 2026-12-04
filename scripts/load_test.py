"""并发写压测：SQLite + WAL + `BEGIN IMMEDIATE` 在真实写入路径上的表现。

目的：给「工程与规模化」补一组可复算的数字，而不是写"应该没问题"。

口径（跑之前先读，换口径就算新实验）：

- 写入路径走真实实现：`scheduler.events.append_event()`（校验 → 插事件 → 推进 `turns.seq`），
  与 API 里写事件是同一条代码，不手写 SQL。
- 并发模型：N 个线程各自持连接，同时写**同一个回合**——这是最坏情况（所有写者争同一个行锁）。
- **不重试**：`database is locked` 直接计失败。加退避重试会掩盖锁等待，数字会更好看但更没用。
- 计时只算单次 append 的墙钟耗时（含开事务、校验、提交）。

用法：

    .venv/Scripts/python.exe scripts/load_test.py --workers 8 --events 200
    .venv/Scripts/python.exe scripts/load_test.py --workers 4 --events 200 --json .pytmp/load.json

输出：成功/失败数、锁失败数、p50/p95/max 毫秒、吞吐（成功事件/秒）。
"""

from __future__ import annotations

import argparse
import json
import os
import sqlite3
import statistics
import sys
import threading
import time
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def _seed(db_path: Path) -> str:
    """建一个 RUNNING 回合 + 三步，返回 turn_id。"""
    os.environ["DB_PATH"] = str(db_path)
    from api import db as api_db

    api_db.init_db()
    conn = api_db.get_connection()
    try:
        now = "2026-12-04T00:00:00+00:00"
        conn.execute(
            "INSERT INTO classes (class_id, name, teacher_id, created_at) VALUES (?, ?, ?, ?)",
            ("c-lt", "压测班", "t-lt", now),
        )
        conn.execute(
            "INSERT INTO accounts (user_id, username, display_name, role, class_id, password_digest, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?)",
            ("s-lt", "stu-lt", "压测学生", "student", "c-lt", "x" * 64, now),
        )
        conn.execute(
            "INSERT INTO turns (turn_id, student_id, topic, status, seq, created_at, updated_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?)",
            ("turn-lt", "s-lt", "并发压测", "RUNNING", 0, now, now),
        )
        for order_no in (1, 2, 3):
            conn.execute(
                "INSERT INTO steps (step_id, turn_id, node_ref, status, order_no, created_at)"
                " VALUES (?, ?, ?, ?, ?, ?)",
                (f"st-{order_no}", "turn-lt", f"kp-2.{order_no}", "PENDING", order_no, now),
            )
        conn.commit()
    finally:
        conn.close()
    return "turn-lt"


def _percentile(values: list[float], ratio: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    index = min(len(ordered) - 1, max(0, int(round(ratio * (len(ordered) - 1)))))
    return round(ordered[index], 2)


def run(workers: int, events: int) -> dict[str, Any]:
    tmp_dir = ROOT / ".pytmp" / "load"
    tmp_dir.mkdir(parents=True, exist_ok=True)
    db_path = tmp_dir / "load.db"
    for suffix in ("", "-wal", "-shm"):
        candidate = Path(str(db_path) + suffix)
        if candidate.exists():
            candidate.unlink()

    turn_id = _seed(db_path)

    per_worker = max(1, events // workers)
    error_counts: dict[str, int] = {}
    latencies: list[float] = []
    lock = threading.Lock()
    barrier = threading.Barrier(workers)

    def worker(index: int) -> None:
        from api import db as api_db
        from scheduler.enums import TurnEvent
        from scheduler.events import append_event

        barrier.wait()
        for local in range(per_worker):
            started = time.perf_counter()
            try:
                append_event(
                    turn_id,
                    TurnEvent.HINT_SHOWN,
                    {"level": 1, "order_no": 1},
                )
                elapsed = (time.perf_counter() - started) * 1000
                with lock:
                    latencies.append(elapsed)
            except sqlite3.Error as exc:
                with lock:
                    key = f"{type(exc).__name__}: {exc}"
                    error_counts[key] = error_counts.get(key, 0) + 1
            finally:
                conn = getattr(api_db, "_thread_conn", None)
                if conn is not None:  # 理论上不会走到这里，保留防御
                    conn.close()

    threads = [threading.Thread(target=worker, args=(i,), name=f"w{i}") for i in range(workers)]
    started = time.perf_counter()
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    wall = time.perf_counter() - started

    attempted = per_worker * workers
    succeeded = len(latencies)
    return {
        "workers": workers,
        "events_requested": events,
        "attempted": attempted,
        "succeeded": succeeded,
        "failed": attempted - succeeded,
        "errors": error_counts,
        "wall_seconds": round(wall, 3),
        "throughput": round(succeeded / wall, 1) if wall > 0 else 0.0,
        "p50_ms": _percentile(latencies, 0.50),
        "p95_ms": _percentile(latencies, 0.95),
        "max_ms": round(max(latencies), 2) if latencies else 0.0,
        "mean_ms": round(statistics.fmean(latencies), 2) if latencies else 0.0,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="事件写入并发压测")
    parser.add_argument("--workers", type=int, default=8)
    parser.add_argument("--events", type=int, default=200)
    parser.add_argument("--json", type=Path, default=None)
    args = parser.parse_args(argv)

    if args.workers < 1 or args.events < 1:
        print("workers 与 events 都必须 >= 1", file=sys.stderr)
        return 2

    report = run(args.workers, args.events)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    if args.json is not None:
        args.json.parent.mkdir(parents=True, exist_ok=True)
        args.json.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"已写入 {args.json}")
    return 0 if report["succeeded"] > 0 else 1


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    raise SystemExit(main())
