"""SQLite 连接与路径（唯一 IO 入口）。

不在这里执行 DDL：建表属于启动流程，由 `api/db.py` 的 `init_db()` 负责，
这样只读场景（如用只读库起服务）不会因为 ``PRAGMA journal_mode`` 失败。
"""

from __future__ import annotations

import os
import sqlite3

DEFAULT_DB_PATH = "./app.db"
BUSY_TIMEOUT_MS = 5000


def get_db_path() -> str:
    return os.environ.get("DB_PATH", DEFAULT_DB_PATH)


def get_connection() -> sqlite3.Connection:
    conn = sqlite3.connect(get_db_path())
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    # 并发写撞锁时等待而不是立刻报错；超时仍会以 sqlite3.Error 抛出，
    # 由各层映射为 STORAGE_UNAVAILABLE。
    conn.execute(f"PRAGMA busy_timeout = {BUSY_TIMEOUT_MS}")
    return conn


__all__ = ["BUSY_TIMEOUT_MS", "DEFAULT_DB_PATH", "get_connection", "get_db_path"]
