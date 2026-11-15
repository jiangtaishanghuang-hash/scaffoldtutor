"""Manifest 读取与强校验：JSON、严格字段、重复检测、只读加载。"""

from __future__ import annotations

import json
import string
from dataclasses import dataclass
from pathlib import Path
from types import MappingProxyType
from typing import Mapping

from pydantic import ValidationError

from agents.contracts import AgentManifest, ErrorCode
from agents.schemas import resolve

CREDENTIAL_KEYS: frozenset[str] = frozenset(
    {"apikey", "token", "secret", "password", "accesskey", "credential"}
)


class ManifestLoadError(Exception):
    """加载期受控失败；detail 仅供测试定位，不外泄。"""

    def __init__(self, code: ErrorCode, detail: str) -> None:
        super().__init__(detail)
        self.code = code
        self.detail = detail


@dataclass(frozen=True, slots=True)
class ManifestRegistry:
    by_id: Mapping[str, AgentManifest]

    def get(self, agent_id: str) -> AgentManifest | None:
        return self.by_id.get(agent_id)

    def __contains__(self, agent_id: object) -> bool:
        return agent_id in self.by_id

    def __len__(self) -> int:
        return len(self.by_id)


def _normalize_key(key: str) -> str:
    return key.lower().replace("_", "").replace("-", "")


def _has_credential_key(raw: Mapping[str, object]) -> bool:
    return any(_normalize_key(key) in CREDENTIAL_KEYS for key in raw)


def _resolve_prompt(raw: str, base: Path, root: Path) -> str:
    candidate = (base / raw).resolve()
    if not candidate.is_relative_to(root.resolve()):
        raise ManifestLoadError(
            ErrorCode.MANIFEST_INVALID, f"prompt escapes manifest root: {raw}"
        )
    if candidate.is_file():
        text = candidate.read_text(encoding="utf-8")
    elif "\n" in raw:
        text = raw
    else:
        raise ManifestLoadError(ErrorCode.MANIFEST_INVALID, f"prompt missing: {raw}")
    if not text.strip():
        raise ManifestLoadError(ErrorCode.MANIFEST_INVALID, "prompt is blank")
    return text


def extract_template_vars(template: str) -> frozenset[str]:
    """提取模板中的 {var} 变量名，供调用方做变量完备性校验。"""
    names: set[str] = set()
    for _, field_name, _, _ in string.Formatter().parse(template):
        if field_name:
            names.add(field_name.split(".")[0].split("[")[0])
    return frozenset(names)


def _load_one(path: Path) -> AgentManifest:
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise ManifestLoadError(
            ErrorCode.MANIFEST_INVALID, f"{path.name}: unreadable ({type(exc).__name__})"
        ) from None

    if not isinstance(raw, dict):
        raise ManifestLoadError(ErrorCode.MANIFEST_INVALID, f"{path.name}: not an object")
    if _has_credential_key(raw):
        raise ManifestLoadError(
            ErrorCode.MANIFEST_INVALID, f"{path.name}: credential field present"
        )

    try:
        manifest = AgentManifest.model_validate(raw)
    except ValidationError as exc:
        summary = ",".join(sorted({str(err["loc"][0]) for err in exc.errors()}))
        raise ManifestLoadError(
            ErrorCode.MANIFEST_INVALID, f"{path.name}: invalid ({summary})"
        ) from None

    prompt_text = _resolve_prompt(manifest.prompt, path.parent, path.parent.parent)
    if resolve(manifest.output_schema) is None:
        raise ManifestLoadError(
            ErrorCode.OUTPUT_SCHEMA_UNKNOWN, f"{path.name}: {manifest.output_schema}"
        )
    return manifest.model_copy(update={"prompt": prompt_text})


def load_manifests(directory: str | Path) -> ManifestRegistry:
    """只读加载目录下全部 *.json manifest；任何非法配置均受控失败。"""
    base = Path(directory)
    if not base.is_dir():
        raise ManifestLoadError(ErrorCode.MANIFEST_INVALID, "manifest directory missing")

    files = sorted(base.glob("*.json"))
    if not files:
        raise ManifestLoadError(ErrorCode.MANIFEST_INVALID, "manifest directory empty")

    loaded: dict[str, AgentManifest] = {}
    for path in files:
        manifest = _load_one(path)
        if manifest.agent_id in loaded:
            raise ManifestLoadError(
                ErrorCode.MANIFEST_DUPLICATE, f"duplicate agent_id: {manifest.agent_id}"
            )
        loaded[manifest.agent_id] = manifest

    return ManifestRegistry(by_id=MappingProxyType(loaded))


__all__ = [
    "CREDENTIAL_KEYS",
    "ManifestLoadError",
    "ManifestRegistry",
    "extract_template_vars",
    "load_manifests",
]