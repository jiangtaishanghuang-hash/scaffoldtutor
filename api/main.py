from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from typing import AsyncIterator

from fastapi import FastAPI

from api.auth.config import load_auth_config
from api.auth.seed import seed_demo_data
from api.db import init_db, kb_schema_ok
from api.errors import register_exception_handlers
from api.routes import (
    assessments,
    auth,
    class_report,
    teacher_copilot,
    class_matrix,
    classes,
    evaluations,
    health,
    heatmap,
    hints,
    kb,
    knowledge_map,
    mastery,
    path_adjustments,
    plan_versions,
    preferences,
    progress,
    submissions,
    turn_heatmap,
    turns,
)
from lightweight.routing import RoutingConfig

logger = logging.getLogger("api")

LOG_FORMAT = "%(asctime)s %(levelname)s %(name)s: %(message)s"


def configure_logging() -> None:
    """进程级日志配置放在启动钩子里，import 本模块不产生副作用。

    `logging.basicConfig` 在根 logger 已有 handler 时是空操作，因此
    多个 TestClient 反复启动也不会重复添加 handler。
    """
    logging.basicConfig(level=logging.INFO, format=LOG_FORMAT)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    configure_logging()
    auth_config = load_auth_config()
    logger.info("startup: auth configuration validated")
    if not auth_config.cookie_secure:
        logger.warning(
            "startup: AUTH_COOKIE_SECURE=0 — session cookie travels over plain "
            "HTTP; only acceptable for the local demo. Set AUTH_COOKIE_SECURE=1 "
            "whenever the service is served over HTTPS."
        )
    try:
        routing = RoutingConfig.load()
        unset_tiers = sorted(
            name
            for name, model in routing.tiers.items()
            if not isinstance(model, str)
            or not model.strip()
            or model.strip().casefold() == "unset"
            or model.strip().startswith("<")
        )
        if unset_tiers:
            logger.warning(
                "startup: model routing tiers still unset: %s",
                ", ".join(unset_tiers),
            )
    except Exception:
        logger.warning("startup: model routing config check skipped")
    if init_db():
        logger.info("startup: storage initialized (tables ready)")
        if not kb_schema_ok():
            logger.warning(
                "startup: knowledge base disabled by schema self-check"
            )
    else:
        logger.error(
            "startup: storage initialization failed; service running degraded"
        )
    created = seed_demo_data()
    if created["classes"] or created["accounts"]:
        logger.info(
            "startup: seed data applied (classes=%s accounts=%s)",
            created["classes"],
            created["accounts"],
        )
    yield


app = FastAPI(
    title="CodeArts Agent Backend Skeleton",
    version="0.1.0",
    lifespan=lifespan,
)

app.include_router(health.router)
app.include_router(turns.router)
app.include_router(plan_versions.router)
app.include_router(auth.router)
app.include_router(classes.router)
app.include_router(kb.router)
app.include_router(heatmap.router)
app.include_router(turn_heatmap.router)
app.include_router(evaluations.router)
app.include_router(evaluations.turns_router)
app.include_router(evaluations.classes_router)
app.include_router(hints.router)
app.include_router(submissions.router)
app.include_router(assessments.router)
app.include_router(assessments.form_router)
app.include_router(progress.router)
app.include_router(preferences.router)
app.include_router(path_adjustments.router)
app.include_router(path_adjustments.decisions_router)
app.include_router(knowledge_map.router)
app.include_router(class_report.router)
app.include_router(teacher_copilot.router)
app.include_router(class_matrix.router)
app.include_router(mastery.router)
register_exception_handlers(app)
