from __future__ import annotations

import os
from dataclasses import dataclass
from enum import StrEnum


class ConfigErrorCode(StrEnum):
    MISSING_AGENT_MODEL_CONFIG = "MISSING_AGENT_MODEL_CONFIG"


class ConfigError(Exception):
    """配置缺失：只暴露缺失键名，不暴露任何已配置值。"""

    def __init__(self, missing: tuple[str, ...]) -> None:
        self.code = ConfigErrorCode.MISSING_AGENT_MODEL_CONFIG
        self.missing = missing
        super().__init__("missing agent model config: " + ", ".join(missing))


@dataclass(frozen=True, slots=True)
class AgentModelConfig:
    api_key: str
    base_url: str
    model_name: str


class Config:
    """无状态视图：每次属性访问都读环境，便于运行期轮换与测试注入。"""

    @property
    def AGENT_MODEL_API_KEY(self) -> str:
        return os.environ.get("AGENT_MODEL_API_KEY", "")

    @property
    def AGENT_MODEL_BASE_URL(self) -> str:
        return os.environ.get("AGENT_MODEL_BASE_URL", "")

    @property
    def AGENT_MODEL_NAME(self) -> str:
        return os.environ.get("AGENT_MODEL_NAME", "")


cfg = Config()


def load_agent_model_config() -> AgentModelConfig:
    values = {
        "AGENT_MODEL_API_KEY": cfg.AGENT_MODEL_API_KEY.strip(),
        "AGENT_MODEL_BASE_URL": cfg.AGENT_MODEL_BASE_URL.strip(),
        "AGENT_MODEL_NAME": cfg.AGENT_MODEL_NAME.strip(),
    }
    missing = tuple(sorted(key for key, value in values.items() if not value))
    if missing:
        raise ConfigError(missing)
    return AgentModelConfig(
        api_key=values["AGENT_MODEL_API_KEY"],
        base_url=values["AGENT_MODEL_BASE_URL"],
        model_name=values["AGENT_MODEL_NAME"],
    )


def agent_model_config_error() -> ConfigError | None:
    try:
        load_agent_model_config()
    except ConfigError as exc:
        return exc
    return None