from __future__ import annotations

from collections.abc import Iterator

import pytest

from api import db as api_db
from api.auth.ratelimit import ip_limiter, login_limiter
from api.auth.seed import seed_demo_data

SECRET = "0123456789abcdef0123456789abcdef"
SEED_PASSWORD = "demo-pass-123"


@pytest.fixture()
def auth_env(tmp_path, monkeypatch) -> Iterator[None]:
    monkeypatch.setenv("AUTH_COOKIE_SECRET", SECRET)
    monkeypatch.setenv("AUTH_SESSION_TTL_SECONDS", "28800")
    monkeypatch.setenv("AUTH_COOKIE_SECURE", "0")
    monkeypatch.setenv("AUTH_SEED_ENABLED", "1")
    monkeypatch.setenv("AUTH_SEED_PASSWORD", SEED_PASSWORD)
    monkeypatch.setenv("DB_PATH", str(tmp_path / "auth.db"))
    yield


@pytest.fixture()
def auth_db(auth_env) -> Iterator[None]:
    # 登录限流是进程内状态，跨用例必须清零，否则前面的失败用例会把后面锁死。
    login_limiter.reset_all()
    ip_limiter.reset_all()
    assert api_db.init_db() is True
    seed_demo_data()
    yield
    login_limiter.reset_all()
    ip_limiter.reset_all()