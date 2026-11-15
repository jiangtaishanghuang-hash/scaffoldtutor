from __future__ import annotations

import json


def _frame(payload: dict[str, object]) -> bytes:
    data = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
    return f"data: {data}\n\n".encode("utf-8")


def encode_chunk(seq: int, text: str) -> bytes:
    """序列化一个内容片段帧，seq 从 1 严格递增。"""
    return _frame({"type": "chunk", "seq": seq, "text": text})


def encode_done() -> bytes:
    """序列化结束标记帧，全流唯一、不带 seq。"""
    return _frame({"type": "done"})


def encode_error(code: str, message: str) -> bytes:
    """序列化异常终止帧，code 与既有错误码对齐。"""
    return _frame({"type": "error", "code": code, "message": message})