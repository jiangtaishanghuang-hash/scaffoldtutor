"""KP 过关：读 spec、确定性判分、落库、给完成步骤做闸门。

设计边界：
- 只对配置了 spec 的 node_ref 生效；未配置的节点保持原流程，避免阻塞存量课程。
- 判定不依赖模型，客观题在后端算；解释题用关键词规则，后续可替换为 rubric AI。
- 这里只写 mastery_checks，不改 turns/steps 状态；完成步骤仍由状态机负责。
"""

from __future__ import annotations

import json
import sqlite3
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parent.parent
SPEC_PATH = ROOT / "curriculum" / "mastery_specs.yaml"


class MasteryError(ValueError):
    def __init__(self, code: str, message: str, status_code: int = 409) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code


@dataclass(frozen=True)
class Criterion:
    id: str
    kind: str
    prompt: str
    options: dict[str, str] | None
    answer: tuple[str, ...]
    keywords: tuple[str, ...]
    min_keywords: int


@dataclass(frozen=True)
class Spec:
    node_ref: str
    title: str
    criteria: tuple[Criterion, ...]

    @property
    def required_ids(self) -> tuple[str, ...]:
        return tuple(criterion.id for criterion in self.criteria)


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _normalise(value: str) -> str:
    return (
        value.strip()
        .replace(" ", "")
        .replace("（", "(")
        .replace("）", ")")
        .replace("，", ",")
        .lower()
    )


@lru_cache(maxsize=2)
def load_specs(path: str | None = None) -> dict[str, Spec]:
    target = Path(path) if path else SPEC_PATH
    try:
        raw = yaml.safe_load(target.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise MasteryError("MASTERY_SPEC_MISSING", "mastery spec file not found", 503) from exc
    except yaml.YAMLError as exc:
        raise MasteryError("MASTERY_SPEC_INVALID", "mastery spec is not valid yaml", 503) from exc
    if not isinstance(raw, dict) or not isinstance(raw.get("specs"), dict):
        raise MasteryError("MASTERY_SPEC_INVALID", "mastery spec root is invalid", 503)

    specs: dict[str, Spec] = {}
    for node_ref, item in raw["specs"].items():
        if not isinstance(item, dict):
            raise MasteryError("MASTERY_SPEC_INVALID", f"spec {node_ref} is invalid", 503)
        criteria_raw = item.get("criteria")
        if not isinstance(criteria_raw, list) or not criteria_raw:
            raise MasteryError("MASTERY_SPEC_INVALID", f"spec {node_ref} has no criteria", 503)
        criteria: list[Criterion] = []
        for entry in criteria_raw:
            if not isinstance(entry, dict):
                raise MasteryError("MASTERY_SPEC_INVALID", "criterion is invalid", 503)
            cid = str(entry.get("id") or "")
            kind = str(entry.get("type") or "")
            if not cid or kind not in {"choice", "fill", "explain"}:
                raise MasteryError("MASTERY_SPEC_INVALID", f"criterion {cid!r} is invalid", 503)
            options = entry.get("options")
            if options is not None and not isinstance(options, dict):
                raise MasteryError("MASTERY_SPEC_INVALID", f"criterion {cid} options invalid", 503)
            answer = entry.get("answer") or []
            if isinstance(answer, str):
                answer = [answer]
            if kind in {"choice", "fill"} and (
                not isinstance(answer, list) or not answer
            ):
                raise MasteryError("MASTERY_SPEC_INVALID", f"criterion {cid} answer invalid", 503)
            if kind == "explain" and not isinstance(answer, list):
                answer = []
            keywords = entry.get("keywords") or []
            criteria.append(
                Criterion(
                    id=cid,
                    kind=kind,
                    prompt=str(entry.get("prompt") or ""),
                    options={str(k): str(v) for k, v in options.items()} if options else None,
                    answer=tuple(str(item) for item in answer),
                    keywords=tuple(str(item) for item in keywords),
                    min_keywords=int(entry.get("min_keywords") or 1),
                )
            )
        specs[str(node_ref)] = Spec(node_ref=str(node_ref), title=str(item.get("title") or node_ref), criteria=tuple(criteria))
    return specs


def spec_for(node_ref: str) -> Spec | None:
    return load_specs().get(node_ref)


def _step(conn: sqlite3.Connection, turn_id: str, order_no: int) -> sqlite3.Row:
    row = conn.execute(
        "SELECT step_id, turn_id, node_ref, status, order_no FROM steps "
        "WHERE turn_id = ? AND order_no = ?",
        (turn_id, order_no),
    ).fetchone()
    if row is None:
        raise MasteryError("STEP_NOT_FOUND", "step not found", 404)
    return row


def _latest(conn: sqlite3.Connection, turn_id: str, order_no: int) -> sqlite3.Row | None:
    return conn.execute(
        "SELECT check_id, status, answers, result, created_at FROM mastery_checks "
        "WHERE turn_id = ? AND order_no = ? ORDER BY created_at DESC, rowid DESC LIMIT 1",
        (turn_id, order_no),
    ).fetchone()


def _judge(criterion: Criterion, answer: str) -> tuple[bool, str]:
    text = str(answer or "").strip()
    if criterion.kind == "choice":
        return text.upper() in {item.upper() for item in criterion.answer}, "选项已判定"
    if criterion.kind == "fill":
        normal = _normalise(text)
        return normal in {_normalise(item) for item in criterion.answer}, "按标准答案比对"
    hits = [kw for kw in criterion.keywords if kw in text]
    return len(hits) >= criterion.min_keywords, f"命中关键词：{'、'.join(hits) or '无'}"


def get_state(conn: sqlite3.Connection, turn_id: str, order_no: int) -> dict[str, Any]:
    step = _step(conn, turn_id, order_no)
    spec = spec_for(str(step["node_ref"] or ""))
    latest = _latest(conn, turn_id, order_no)
    if spec is None:
        return {
            "turn_id": turn_id,
            "order_no": order_no,
            "node_ref": str(step["node_ref"] or ""),
            "node_title": str(step["node_ref"] or ""),
            "configured": False,
            "status": "NOT_CONFIGURED",
            "can_complete": True,
            "criteria": [],
            "latest": None,
        }
    status = str(latest["status"]) if latest is not None else "NOT_STARTED"
    return {
        "turn_id": turn_id,
        "order_no": order_no,
        "node_ref": spec.node_ref,
        "node_title": spec.title,
        "configured": True,
        "status": status,
        "can_complete": status == "PASSED",
        "criteria": [
            {
                "id": c.id,
                "type": c.kind,
                "prompt": c.prompt,
                "options": c.options,
            }
            for c in spec.criteria
        ],
        "latest": json.loads(str(latest["result"])) if latest is not None else None,
    }


def check(
    conn: sqlite3.Connection, *, turn_id: str, order_no: int, answers: dict[str, str]
) -> dict[str, Any]:
    step = _step(conn, turn_id, order_no)
    if str(step["status"]) != "RUNNING":
        raise MasteryError("STEP_NOT_RUNNING", "step is not running", 409)
    spec = spec_for(str(step["node_ref"] or ""))
    if spec is None:
        raise MasteryError("MASTERY_NOT_CONFIGURED", "no mastery spec for this step", 404)
    known = {c.id for c in spec.criteria}
    if set(answers) - known:
        raise MasteryError("UNKNOWN_CRITERION", "unknown criterion id", 422)
    results = []
    passed_ids: list[str] = []
    for criterion in spec.criteria:
        ok, reason = _judge(criterion, answers.get(criterion.id, ""))
        if ok:
            passed_ids.append(criterion.id)
        results.append(
            {
                "id": criterion.id,
                "passed": ok,
                "reason": reason,
                "answer": answers.get(criterion.id, ""),
            }
        )
    missing = [c.id for c in spec.criteria if c.id not in passed_ids]
    status = "PASSED" if not missing else "FAILED"
    result = {
        "status": status,
        "score": len(passed_ids),
        "total": len(spec.criteria),
        "passed": passed_ids,
        "missing": missing,
        "criteria": results,
    }
    conn.execute(
        "INSERT INTO mastery_checks(check_id, turn_id, order_no, node_ref, answers, result, status, created_at) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        (
            f"mc-{uuid.uuid4().hex}",
            turn_id,
            order_no,
            spec.node_ref,
            json.dumps(answers, ensure_ascii=False),
            json.dumps(result, ensure_ascii=False),
            status,
            _utc_now(),
        ),
    )
    state = get_state(conn, turn_id, order_no)
    state["latest"] = result
    state["status"] = status
    state["can_complete"] = status == "PASSED"
    return state


def can_complete(conn: sqlite3.Connection, turn_id: str, order_no: int) -> bool:
    step = _step(conn, turn_id, order_no)
    if spec_for(str(step["node_ref"] or "")) is None:
        return True
    latest = _latest(conn, turn_id, order_no)
    return latest is not None and str(latest["status"]) == "PASSED"
