"""提示素材加载：`skills/hint.yaml` 是唯一来源。

设计约束（见 v1.5 文档 §4.2 T12）：提示文本与闸门清单归 `skills/`，
阶段清单只在 `workflows/` 声明，所以本模块**不读** stages，也不猜阶段。
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

import yaml

from gate.models import HintMaterial

HINT_PATH = Path(__file__).resolve().parent.parent / "skills" / "hint.yaml"

DEFAULT_FALLBACK_HINT = "未匹配到更具体的提示，请先说明你打算从哪一步入手。"


def parse_hint_material(raw: object) -> HintMaterial:
    """把 yaml 结构投影成只读素材；结构不对就抛 `ValueError`。"""
    if not isinstance(raw, dict):
        raise ValueError("hint material must be a mapping")

    raw_hints = raw.get("hints")
    if not isinstance(raw_hints, list) or not raw_hints:
        raise ValueError("hints must be a non-empty list")
    hints = tuple(str(item).strip() for item in raw_hints if str(item).strip())
    if not hints:
        raise ValueError("hints must contain at least one non-blank entry")

    raw_gate = raw.get("gate_after_hints", [])
    if not isinstance(raw_gate, list):
        raise ValueError("gate_after_hints must be a list")
    gate_items = tuple(str(item).strip() for item in raw_gate if str(item).strip())

    fallback = str(raw.get("fallback_hint") or "").strip() or DEFAULT_FALLBACK_HINT
    return HintMaterial(hints=hints, gate_after_hints=gate_items, fallback_hint=fallback)


@lru_cache(maxsize=4)
def load_hint_material(path: str | None = None) -> HintMaterial:
    """加载素材；默认读仓库内 `skills/hint.yaml`。"""
    target = Path(path) if path else HINT_PATH
    with target.open("r", encoding="utf-8") as handle:
        return parse_hint_material(yaml.safe_load(handle))


def hint_for_level(material: HintMaterial, level: int) -> str:
    """按等级取提示文本；超出素材条目时回落到 fallback。"""
    if level < 1:
        raise ValueError("level must be >= 1")
    index = level - 1
    if index < len(material.hints):
        return material.hints[index]
    return material.fallback_hint
