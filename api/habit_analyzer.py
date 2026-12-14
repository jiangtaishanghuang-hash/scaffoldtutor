"""Rule-based recognition of learning habits from a short self-description.

The contract is intentionally narrow: this is a *recognition* layer, not a
personality diagnosis.  It reads only the text the student wrote, returns a
small set of behavioural factors with the phrases that triggered them, and
never writes a score or a label back to the course record.

A later model-backed implementation can replace ``analyze_habits`` without
changing the HTTP shape.
"""

from __future__ import annotations

import re
from typing import Final, TypedDict


class HabitFactor(TypedDict):
    key: str
    label: str
    value: str
    confidence: float
    evidence: list[str]
    suggestion: str


class HabitAnalysis(TypedDict):
    factors: list[HabitFactor]
    summary: str
    source: str


_FACTOR_RULES: Final[dict[str, dict[str, object]]] = {
    "pace": {
        "label": "学习节奏",
        "default": ("中等节奏", 0.45),
        "options": [
            (
                "稳扎稳打",
                ["慢慢", "一步一步", "细嚼", "不着急", "稳一点", "慢慢来"],
                "把新知识点拆成 15 分钟小段，先理解再练。",
            ),
            (
                "短时冲刺",
                ["快", "冲刺", "集中", "速战", "刷题", "一口气"],
                "用 25 分钟冲刺 + 5 分钟复盘，避免连续硬撑。",
            ),
        ],
    },
    "structure": {
        "label": "讲解结构",
        "default": ("先讲后练", 0.45),
        "options": [
            (
                "例子先行",
                ["例子", "例题", "先看", "案例"],
                "每个新概念先给一个具体例子，再回到定义。",
            ),
            (
                "框架先行",
                ["框架", "大纲", "先理", "结构", "地图", "脉络"],
                "先给知识地图和先后关系，再进入细节。",
            ),
            (
                "动手优先",
                ["动手", "边做", "操作", "练习", "做题"],
                "先做一个小任务，再从任务里抽规则。",
            ),
        ],
    },
    "attention": {
        "label": "专注时长",
        "default": ("25 分钟", 0.45),
        "options": [
            (
                "短时段",
                ["坐不住", "走神", "注意力", "分心", "10分钟", "15分钟"],
                "按 15 分钟一段安排，段间留 3 分钟休息。",
            ),
            (
                "长时段",
                ["30分钟", "45分钟", "长时间", "沉浸", "坐得住"],
                "按 30–45 分钟一段安排，中间只做一次短休息。",
            ),
        ],
    },
    "feedback": {
        "label": "反馈需求",
        "default": ("每步反馈", 0.45),
        "options": [
            (
                "即时确认",
                ["马上", "及时", "立刻", "对答案", "确认", "马上知道"],
                "每一步后给对错和一句原因，不要等到最后。",
            ),
            (
                "阶段复盘",
                ["复盘", "总结", "阶段", "周末", "整体"],
                "每完成一小节做一次复盘，再进入下一节。",
            ),
        ],
    },
    "challenge": {
        "label": "难度偏好",
        "default": ("循序渐进", 0.45),
        "options": [
            (
                "挑战",
                ["挑战", "难一点", "拔高", "拓展", "压轴"],
                "基础题过关后追加一道变式题，不要直接跳到压轴。",
            ),
            (
                "保底",
                ["基础", "保底", "稳", "简单", "先会"],
                "先把基础题做到稳定，再决定是否加难。",
            ),
        ],
    },
    "social": {
        "label": "求助方式",
        "default": ("独立 + 可求助", 0.45),
        "options": [
            (
                "独立完成",
                ["自己", "独立", "安静", "一个人", "先想"],
                "先独立尝试 3 分钟，再打开提示或提问。",
            ),
            (
                "同伴讨论",
                ["同伴", "同学", "一起", "讨论", "小组"],
                "允许先和同伴说一遍思路，再自己复述。",
            ),
            (
                "教师引导",
                ["老师", "讲解", "指导", "提问", "带着"],
                "卡住时先向教师描述卡点，再要下一步提示。",
            ),
        ],
    },
}

_DEFAULT_PHRASES: Final[dict[str, str]] = {
    "pace": "按自己的节奏推进",
    "structure": "按当前计划的结构学习",
    "attention": "按 25 分钟一段安排",
    "feedback": "每步得到一次反馈",
    "challenge": "从基础题开始逐步加难",
    "social": "先独立尝试，再决定是否求助",
}


def _matches(text: str, phrases: list[str]) -> list[str]:
    return [phrase for phrase in phrases if phrase in text]


def analyze_habits(text: str) -> HabitAnalysis:
    """Return six behavioural factors and the phrases that support them."""
    normalized = re.sub(r"\s+", " ", text).strip()
    factors: list[HabitFactor] = []
    for key, spec in _FACTOR_RULES.items():
        options = spec["options"]  # type: ignore[assignment]
        best_value = str(spec["default"][0])  # type: ignore[index]
        best_confidence = float(spec["default"][1])  # type: ignore[index]
        best_evidence: list[str] = []
        best_suggestion = _DEFAULT_PHRASES[key]
        for value, phrases, suggestion in options:  # type: ignore[misc]
            hits = _matches(normalized, phrases)
            if len(hits) > len(best_evidence):
                best_value = str(value)
                best_confidence = min(0.9, 0.55 + 0.1 * len(hits))
                best_evidence = hits[:3]
                best_suggestion = str(suggestion)
        factors.append(
            {
                "key": key,
                "label": str(spec["label"]),
                "value": best_value,
                "confidence": round(best_confidence, 2),
                "evidence": best_evidence,
                "suggestion": best_suggestion,
            }
        )
    summary = "；".join(f"{item['label']}：{item['value']}" for item in factors[:3])
    return {"factors": factors, "summary": summary, "source": "rules"}
