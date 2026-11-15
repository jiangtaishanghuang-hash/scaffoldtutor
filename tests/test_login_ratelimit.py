"""登录限流用例：失败计数、锁定、成功清零、窗口过期。"""

from __future__ import annotations

import ipaddress

import pytest
from starlette.requests import Request

from api.auth.ratelimit import LoginRateLimiter, resolve_client_ip, user_key
from api.errors import ApiError

GOOD_PASSWORD = "demo-pass-123"
BAD_PASSWORD = "wrong-password"


class FakeClock:
    def __init__(self, now: float = 1000.0) -> None:
        self.now = now

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


def _limiter(clock: FakeClock, **kwargs: float) -> LoginRateLimiter:
    return LoginRateLimiter(
        max_failures=3,
        window_seconds=60.0,
        lockout_seconds=120.0,
        clock=clock,
        **kwargs,
    )


def test_failures_below_threshold_do_not_lock() -> None:
    clock = FakeClock()
    limiter = _limiter(clock)
    key = user_key("student1")

    limiter.record_failure(key)
    limiter.record_failure(key)

    limiter.check(key)  # 不抛


def test_reaching_threshold_locks_and_returns_429() -> None:
    clock = FakeClock()
    limiter = _limiter(clock)
    key = user_key("student1")

    for _ in range(3):
        limiter.record_failure(key)

    with pytest.raises(ApiError) as excinfo:
        limiter.check(key)

    assert excinfo.value.status_code == 429
    assert excinfo.value.code == "AUTH_RATE_LIMITED"


def test_lock_expires_after_lockout_window() -> None:
    clock = FakeClock()
    limiter = _limiter(clock)
    key = user_key("student1")

    for _ in range(3):
        limiter.record_failure(key)

    clock.advance(121.0)
    limiter.check(key)  # 锁定解除，不抛

    # 解除后计数已清空，再失败一次不该立刻再次锁定
    limiter.record_failure(key)
    limiter.check(key)


def test_success_resets_counter() -> None:
    clock = FakeClock()
    limiter = _limiter(clock)
    key = user_key("student1")

    limiter.record_failure(key)
    limiter.record_failure(key)
    limiter.reset(key)
    limiter.record_failure(key)
    limiter.record_failure(key)

    limiter.check(key)


def test_failures_outside_window_are_ignored() -> None:
    clock = FakeClock()
    limiter = _limiter(clock)
    key = user_key("student1")

    limiter.record_failure(key)
    limiter.record_failure(key)
    clock.advance(61.0)
    limiter.record_failure(key)

    limiter.check(key)


def test_user_key_is_case_and_space_insensitive() -> None:
    assert user_key("  Student1 ") == user_key("student1")


def test_login_route_locks_after_repeated_failures(auth_db) -> None:
    from fastapi import Response

    from api.auth.ratelimit import login_limiter
    from api.auth.schemas import LoginRequest
    from api.routes.auth import login

    key = user_key("student1")

    for _ in range(5):
        with pytest.raises(ApiError) as excinfo:
            login(
                LoginRequest(username="student1", password=BAD_PASSWORD),
                Response(),
            )
        assert excinfo.value.code == "AUTH_INVALID_CREDENTIALS"

    with pytest.raises(ApiError) as excinfo:
        login(LoginRequest(username="student1", password=GOOD_PASSWORD), Response())

    assert excinfo.value.status_code == 429
    assert excinfo.value.code == "AUTH_RATE_LIMITED"

    login_limiter.reset(key)
    login(LoginRequest(username="student1", password=GOOD_PASSWORD), Response())


def test_ip_dimension_locks_username_spraying(auth_db) -> None:
    from fastapi import Response

    from api.auth.ratelimit import MAX_FAILURES_PER_IP, ip_key, ip_limiter
    from api.auth.schemas import LoginRequest
    from api.routes.auth import login

    ipk = ip_key("10.0.0.7")

    # 20 个不同用户名各失败 1 次：账号维度谁都没到 5 次，锁不上。
    for index in range(MAX_FAILURES_PER_IP):
        with pytest.raises(ApiError) as excinfo:
            login(
                LoginRequest(username=f"spray{index}", password=BAD_PASSWORD),
                Response(),
                ipk,
            )
        assert excinfo.value.code == "AUTH_INVALID_CREDENTIALS"
        assert excinfo.value.status_code == 401

    # 但 IP 维度已经打满，此后同一出口换任何用户名都会被挡在 login_ip_throttle。
    with pytest.raises(ApiError) as excinfo:
        ip_limiter.check(ipk)

    assert excinfo.value.status_code == 429
    assert excinfo.value.code == "AUTH_RATE_LIMITED"


def test_account_lockout_and_ip_lockout_are_independent(auth_db) -> None:
    from fastapi import Response

    from api.auth.ratelimit import ip_key, ip_limiter, login_limiter, user_key
    from api.auth.schemas import LoginRequest
    from api.routes.auth import login

    ipk = ip_key("10.0.0.8")

    for _ in range(5):
        with pytest.raises(ApiError):
            login(
                LoginRequest(username="student1", password=BAD_PASSWORD),
                Response(),
                ipk,
            )

    # 账号被锁，但 IP 只积了 5 次（阈值 20），别的账号还能登录。
    login_limiter.reset(user_key("student1"))
    login(LoginRequest(username="student2", password=GOOD_PASSWORD), Response(), ipk)
    ip_limiter.check(ipk)  # 不抛：成功登录没有把 IP 计数洗掉，也没锁

    # 成功登录不应清零 IP 维度，否则攻击者与任一正常用户共享出口即可洗白。
    assert ip_limiter.check(ipk) is None


def test_successful_login_does_not_launder_ip_counter(auth_db) -> None:
    from fastapi import Response

    from api.auth.ratelimit import MAX_FAILURES_PER_IP, ip_key, ip_limiter
    from api.auth.schemas import LoginRequest
    from api.routes.auth import login

    ipk = ip_key("10.0.0.9")

    for index in range(MAX_FAILURES_PER_IP - 1):
        with pytest.raises(ApiError):
            login(
                LoginRequest(username=f"spray{index}", password=BAD_PASSWORD),
                Response(),
                ipk,
            )

    # 中途一次成功登录：若它顺手 reset 了 IP，下面的第 20 次失败就不会锁。
    login(LoginRequest(username="student1", password=GOOD_PASSWORD), Response(), ipk)

    with pytest.raises(ApiError):
        login(
            LoginRequest(username="spray-last", password=BAD_PASSWORD),
            Response(),
            ipk,
        )

    with pytest.raises(ApiError) as excinfo:
        ip_limiter.check(ipk)
    assert excinfo.value.code == "AUTH_RATE_LIMITED"


def test_tracked_keys_are_bounded_under_sweep_pressure() -> None:
    clock = FakeClock()
    limiter = LoginRateLimiter(max_failures=10_000, clock=clock)

    for index in range(5000):
        limiter.record_failure(f"user:flood{index}")

    # 计数表不能无限增长：超过 _MAX_TRACKED_KEYS 后必须被清扫/清空。
    assert len(limiter._failures) <= 4096

def _request(peer: str | None, xff: str | None = None) -> Request:
    headers = [] if xff is None else [(b"x-forwarded-for", xff.encode())]
    client = None if peer is None else (peer, 0)
    return Request({"type": "http", "headers": headers, "client": client})


def test_xff_is_ignored_without_trusted_proxies() -> None:
    # 未配置可信代理时头部完全由客户端控制，读它等于允许随意切换限流键。
    request = _request("10.0.0.7", "1.2.3.4")

    assert resolve_client_ip(request, ()) == "10.0.0.7"


def test_xff_picks_rightmost_untrusted_hop() -> None:
    trusted = (ipaddress.ip_network("10.0.0.0/8"),)
    request = _request("10.0.0.7", "1.2.3.4, 10.1.1.1, 10.2.2.2")

    # 最右两跳由可信代理追加，最左的 1.2.3.4 才是客户端真实来源。
    assert resolve_client_ip(request, trusted) == "1.2.3.4"


def test_xff_stops_at_first_untrusted_hop_from_right() -> None:
    trusted = (ipaddress.ip_network("10.0.0.0/8"),)
    request = _request("10.0.0.7", "1.2.3.4, 2.3.4.5, 10.1.1.1")

    # 从右往左第一个非可信跳是 2.3.4.5，再往左的段不可信，不能取。
    assert resolve_client_ip(request, trusted) == "2.3.4.5"


def test_xff_accepts_bracketed_ipv6_hop() -> None:
    trusted = (ipaddress.ip_network("10.0.0.0/8"),)
    request = _request("10.0.0.7", "[2001:db8::1], 10.1.1.1")

    assert resolve_client_ip(request, trusted) == "2001:db8::1"


@pytest.mark.parametrize(
    "xff",
    [
        None,
        "",
        "not-an-ip",
        "10.1.1.1, 10.2.2.2",
    ],
)
def test_xff_falls_back_to_peer_on_unusable_chain(xff: str | None) -> None:
    trusted = (ipaddress.ip_network("10.0.0.0/8"),)

    # 无头 / 空头 / 全非法 / 整条链都可信：都收敛到直连对端，不抛错。
    assert resolve_client_ip(_request("10.0.0.7", xff), trusted) == "10.0.0.7"


def test_xff_skips_unparsable_hop_and_continues_left() -> None:
    trusted = (ipaddress.ip_network("10.0.0.0/8"),)

    # 右侧垃圾段被跳过，继续往左取第一个合法且非可信的跳。
    assert resolve_client_ip(_request("10.0.0.7", "1.2.3.4, garbage"), trusted) == "1.2.3.4"


def test_resolve_client_ip_handles_missing_client() -> None:
    trusted = (ipaddress.ip_network("10.0.0.0/8"),)

    assert resolve_client_ip(_request(None, "1.2.3.4"), trusted) is None
    assert resolve_client_ip(_request(None), trusted) is None

