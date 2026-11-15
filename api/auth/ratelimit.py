"""登录失败速率限制（进程内）。

约束：
- 只做「同一账号/同一 IP 在窗口内失败过多就短期锁定」，不引入外部存储；
- 进程内状态：多 worker 部署时各自计数（限制变宽松但不会误放行），
  这是本卡可接受的取舍，已登记在 tech_debt；
- 成功登录只清零账号维度，不清零 IP 维度：否则攻击者与任一正常用户共享
  NAT 出口时，只要有人登录成功就替攻击者把 IP 计数洗掉；
- 两个维度阈值不同：账号 5 次/5 分钟（单账号撞库），IP 20 次/5 分钟
  （换用户名 spray）。IP 阈值不能取 5，否则一个教室/机房共用一个出口 NAT
  时，几十个学生里几个手抖就会把全班锁死。
"""

from __future__ import annotations

import ipaddress
import threading
import time
from collections import deque
from collections.abc import Callable

from starlette.requests import Request

from api.auth.config import TrustedProxy
from api.auth.errors import auth_rate_limited

MAX_FAILURES = 5
MAX_FAILURES_PER_IP = 20
WINDOW_SECONDS = 300.0
LOCKOUT_SECONDS = 300.0

# 计数表上限：正常流量远达不到，超过说明有人在用大量不同用户名/来源扫，
# 此时清掉过期条目；若清完仍超限，说明是持续攻击，直接清空（宁可放宽
# 也不让进程内存被无限撑大）。
_MAX_TRACKED_KEYS = 4096


class LoginRateLimiter:
    def __init__(
        self,
        *,
        max_failures: int = MAX_FAILURES,
        window_seconds: float = WINDOW_SECONDS,
        lockout_seconds: float = LOCKOUT_SECONDS,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._max_failures = max_failures
        self._window = window_seconds
        self._lockout = lockout_seconds
        self._clock = clock
        self._failures: dict[str, deque[float]] = {}
        self._locked_until: dict[str, float] = {}
        self._lock = threading.Lock()

    def check(self, key: str) -> None:
        """命中锁定则抛 429；锁定过期则自动解除。"""
        now = self._clock()
        with self._lock:
            until = self._locked_until.get(key)
            if until is None:
                return
            if now < until:
                raise auth_rate_limited()
            self._locked_until.pop(key, None)
            self._failures.pop(key, None)

    def record_failure(self, key: str) -> None:
        now = self._clock()
        with self._lock:
            recent = self._failures.setdefault(key, deque())
            recent.append(now)
            while recent and now - recent[0] > self._window:
                recent.popleft()
            if len(recent) >= self._max_failures:
                self._locked_until[key] = now + self._lockout
                recent.clear()
            if len(self._failures) + len(self._locked_until) > _MAX_TRACKED_KEYS:
                self._sweep(now)

    def reset(self, key: str) -> None:
        with self._lock:
            self._failures.pop(key, None)
            self._locked_until.pop(key, None)

    def reset_all(self) -> None:
        with self._lock:
            self._failures.clear()
            self._locked_until.clear()

    def _sweep(self, now: float) -> None:
        """调用方必须已持有 self._lock。"""
        stale = [
            key
            for key, stamps in self._failures.items()
            if not stamps or now - stamps[-1] > self._window
        ]
        for key in stale:
            self._failures.pop(key, None)
        for key, until in list(self._locked_until.items()):
            if now >= until:
                self._locked_until.pop(key, None)
        if len(self._failures) + len(self._locked_until) > _MAX_TRACKED_KEYS:
            self._failures.clear()
            self._locked_until.clear()


login_limiter = LoginRateLimiter()
ip_limiter = LoginRateLimiter(max_failures=MAX_FAILURES_PER_IP)


def user_key(username: str) -> str:
    return f"user:{username.strip().lower()}"


def ip_key(host: str | None) -> str:
    return f"ip:{host or 'unknown'}"


# X-Forwarded-For 乐观上限：正常链路远达不到，超过说明有人在堆伪造段，
# 只取最右侧若干段，避免被超长头部拖慢解析。
_MAX_FORWARDED_HOPS = 32


def resolve_client_ip(
    request: Request, trusted: tuple[TrustedProxy, ...]
) -> str | None:
    """解析真实客户端 IP。

    未配置可信代理（trusted 为空）时逐字节保持历史行为：直接返回
    request.client.host，绝不读 X-Forwarded-For —— 此时头部完全由客户端控制，
    读它等于让攻击者随意切换限流键。

    配置了可信代理后，从右往左遍历 X-Forwarded-For：右侧的跳由可信代理追加，
    可以跳过；第一个非可信跳就是真实来源。注意不能取首跳 —— 最左段是客户端
    自己写的，取它会让伪造一个随机值就绕开 IP 维度限流。

    任何异常情况（无头、空段、非法 IP、整条链都可信）都收敛到
    request.client.host，不抛错。
    """
    peer = request.client.host if request.client is not None else None
    if not trusted or peer is None:
        return peer

    raw = request.headers.get("x-forwarded-for")
    if not raw:
        return peer

    hops = raw.split(",")[-_MAX_FORWARDED_HOPS:]
    for segment in reversed(hops):
        candidate = segment.strip()
        if candidate.startswith("[") and candidate.endswith("]"):
            candidate = candidate[1:-1]
        if not candidate:
            continue
        try:
            addr = ipaddress.ip_address(candidate)
        except ValueError:
            continue
        if any(addr in network for network in trusted):
            continue
        return str(addr)
    return peer


__all__ = [
    "MAX_FAILURES_PER_IP",
    "LoginRateLimiter",
    "ip_key",
    "ip_limiter",
    "login_limiter",
    "resolve_client_ip",
    "user_key",
]
