from __future__ import annotations

import json
import logging
from typing import Any

logger = logging.getLogger("api.auth.audit")


def log_auth_event(
    event: str,
    outcome: str,
    *,
    user: str | None = None,
    reason: str | None = None,
    target: str | None = None,
) -> None:
    record: dict[str, Any] = {"event": event, "outcome": outcome}
    if user is not None:
        record["user"] = user
    if reason is not None:
        record["reason"] = reason
    if target is not None:
        record["target"] = target
    logger.info(json.dumps(record, ensure_ascii=True, sort_keys=True))