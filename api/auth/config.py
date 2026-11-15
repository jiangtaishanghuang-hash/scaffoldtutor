from __future__ import annotations

import ipaddress
import os
from dataclasses import dataclass

TrustedProxy = ipaddress.IPv4Network | ipaddress.IPv6Network

DEFAULT_SESSION_TTL_SECONDS = 28800
MIN_SESSION_TTL_SECONDS = 300
MAX_SESSION_TTL_SECONDS = 604800
MIN_SECRET_BYTES = 32


class AuthConfigError(Exception):
    pass


@dataclass(frozen=True, slots=True)
class AuthConfig:
    cookie_secret: str
    session_ttl_seconds: int
    cookie_secure: bool
    seed_enabled: bool
    seed_password: str | None


def _parse_bool(raw: str | None, default: bool) -> bool:
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def parse_trusted_proxies(raw: str | None) -> tuple[TrustedProxy, ...]:
    """解析 AUTH_TRUSTED_PROXIES（逗号分隔的 CIDR/IP）。

    未配置或全空白返回空元组，表示不信任任何代理 —— 此时绝不读 X-Forwarded-For，
    与历史行为逐字节一致。任一段非法直接报错，避免配置写错后静默降级成
    「谁都不信」或「全都信」。
    """
    if raw is None or not raw.strip():
        return ()
    networks: list[TrustedProxy] = []
    for segment in raw.split(","):
        item = segment.strip()
        if not item:
            continue
        try:
            networks.append(ipaddress.ip_network(item, strict=False))
        except ValueError as exc:
            raise AuthConfigError(
                f"AUTH_TRUSTED_PROXIES contains invalid entry: {item}"
            ) from exc
    return tuple(networks)


def trusted_proxies_from_env() -> tuple[TrustedProxy, ...]:
    return parse_trusted_proxies(os.environ.get("AUTH_TRUSTED_PROXIES"))


def load_auth_config() -> AuthConfig:
    secret = os.environ.get("AUTH_COOKIE_SECRET", "")
    if len(secret.encode("utf-8")) < MIN_SECRET_BYTES:
        raise AuthConfigError(
            "AUTH_COOKIE_SECRET is missing or shorter than 32 bytes"
        )

    raw_ttl = os.environ.get("AUTH_SESSION_TTL_SECONDS")
    if raw_ttl is None:
        ttl = DEFAULT_SESSION_TTL_SECONDS
    else:
        try:
            ttl = int(raw_ttl)
        except (TypeError, ValueError) as exc:
            raise AuthConfigError(
                "AUTH_SESSION_TTL_SECONDS must be an integer"
            ) from exc
        if not MIN_SESSION_TTL_SECONDS <= ttl <= MAX_SESSION_TTL_SECONDS:
            raise AuthConfigError(
                "AUTH_SESSION_TTL_SECONDS must be between 300 and 604800"
            )

    seed_password = os.environ.get("AUTH_SEED_PASSWORD") or None

    return AuthConfig(
        cookie_secret=secret,
        session_ttl_seconds=ttl,
        cookie_secure=_parse_bool(os.environ.get("AUTH_COOKIE_SECURE"), False),
        seed_enabled=_parse_bool(os.environ.get("AUTH_SEED_ENABLED"), True),
        seed_password=seed_password,
    )