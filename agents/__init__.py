"""T7 AgentUnit 包出口：调用方只通过 run_agent 使用本模块。"""

from __future__ import annotations

from agents.contracts import (
    AgentCallRecord,
    AgentError,
    AgentManifest,
    AgentOutcome,
    AgentRequest,
    AgentUsage,
    ErrorCode,
    FailureRateStats,
)
from agents.manifest import ManifestLoadError, ManifestRegistry, load_manifests
from agents.unit import (
    AgentFailure,
    AssembledMessages,
    DefaultMessageAssembler,
    MessageAssembler,
    run_agent,
)

__all__ = [
    "AgentCallRecord",
    "AgentError",
    "AgentFailure",
    "AgentManifest",
    "AgentOutcome",
    "AgentRequest",
    "AgentUsage",
    "AssembledMessages",
    "DefaultMessageAssembler",
    "ErrorCode",
    "FailureRateStats",
    "ManifestLoadError",
    "ManifestRegistry",
    "MessageAssembler",
    "load_manifests",
    "run_agent",
]