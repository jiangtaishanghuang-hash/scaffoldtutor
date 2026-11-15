from __future__ import annotations

# 可配置项：片段间隔（毫秒）与片段数量；替换文本源时无需改动调用方。
CHUNK_INTERVAL_MS = 400
DEFAULT_CHUNK_COUNT = 8

_TEMPLATE_LINES: tuple[str, ...] = (
    "收到你的学习主题：{topic}",
    "我们先从整体框架说起。",
    "围绕这个主题，可以拆成几个关键问题：",
    "第一，它要解决的核心问题是什么；",
    "第二，有哪些常见误区需要避开；",
    "第三，如何用最小可复现的例子验证理解。",
    "以上三点，建议你先用自己的话复述一遍，再进入下一步。",
    "（以上为演示用占位内容，尚未接入真实模型。）",
)


def build_chunks(topic: str) -> list[str]:
    """确定性纯函数：同一主题必得同一片段序列。

    禁止任何模型调用与网络外呼；后续替换为真实生成时仅需改此函数。
    """
    lines = _TEMPLATE_LINES[:DEFAULT_CHUNK_COUNT]
    return [line.format(topic=topic) for line in lines]