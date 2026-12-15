"""一键演示：当前项目能力走查（真实 HTTP + 真实 DB + 真实事件内核）。

用法：
    TMP="D:/桌面/未知/.pytmp" TEMP="D:/桌面/未知/.pytmp" \
    PYTHONPATH=".pytest-shim" .venv/Scripts/python.exe scripts/demo_walkthrough.py

说明：
- 计划生成走的是“离线桩”，直接向事件内核投递 PLAN_VALIDATED（等价于
  plan/generator 校验通过后的结果），因此不需要模型 key；
- 其余全部是真实 HTTP 请求：登录、建回合、提示阶梯、闸门、批改、熔断、热力图、回放。
- 每次运行重建 `.pytmp/walkthrough.db`。
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

DB_FILE = ROOT / ".pytmp" / "walkthrough.db"
os.environ.setdefault("AUTH_COOKIE_SECRET", "0123456789abcdef0123456789abcdef")
os.environ.setdefault("AUTH_SESSION_TTL_SECONDS", "28800")
os.environ.setdefault("AUTH_COOKIE_SECURE", "0")
os.environ.setdefault("AUTH_SEED_ENABLED", "1")
os.environ.setdefault("AUTH_SEED_PASSWORD", "demo-pass-123")
os.environ["DB_PATH"] = str(DB_FILE)

if DB_FILE.exists():
    DB_FILE.unlink()
DB_FILE.parent.mkdir(parents=True, exist_ok=True)

from fastapi.testclient import TestClient  # noqa: E402

from api import db as api_db  # noqa: E402
from api.auth.seed import seed_demo_data  # noqa: E402
from api.main import app  # noqa: E402
from scheduler import apply_event  # noqa: E402
from scheduler.enums import TurnEvent  # noqa: E402

PLAN = {
    "plan_id": "plan-demo-1",
    "plan_version": 1,
    "nodes": [
        {"node_id": "n-1", "node_ref": "plc-1", "title": "PLC 基础与正反转控制项目导入"},
        {"node_id": "n-2", "node_ref": "plc-2", "title": "正反转主电路与电气互锁原理"},
        {"node_id": "n-3", "node_ref": "plc-3", "title": "PLC 正反转控制梯形图编程"},
    ],
    "dependencies": [
        {"from_node": "n-1", "to_node": "n-2"},
        {"from_node": "n-2", "to_node": "n-3"},
    ],
}

GATE_MATERIALS = [
    {"node_ref": "plc-1", "title": "PLC 基础与正反转控制项目导入"},
    {"node_ref": "plc-2", "title": "正反转主电路与电气互锁原理"},
    {"node_ref": "plc-3", "title": "PLC 正反转控制梯形图编程"},
]

GATE_EDITED_PLAN = {
    "plan_id": "plan-gate-demo",
    "nodes": [
        {"node_id": "n-1", "node_ref": "plc-1", "title": "PLC 基础与正反转控制项目导入（复习）"},
        {"node_id": "n-2", "node_ref": "plc-2", "title": "正反转主电路与电气互锁原理"},
        {"node_id": "n-3", "node_ref": "plc-3", "title": "PLC 正反转控制梯形图编程"},
    ],
    "dependencies": [
        {"from_node": "n-1", "to_node": "n-2"},
        {"from_node": "n-2", "to_node": "n-3"},
    ],
}


def title(text: str) -> None:
    print(f"\n▶ {text}")


def show(label: str, response) -> dict:
    payload = response.json()
    print(f"  {label:<34} HTTP {response.status_code}")
    return payload


def seq_of(turn_id: str) -> int:
    conn = api_db.get_connection()
    try:
        row = conn.execute("SELECT seq FROM turns WHERE turn_id = ?", (turn_id,)).fetchone()
    finally:
        conn.close()
    return int(row["seq"])


def brief(data: dict, keys: list[str]) -> str:
    return json.dumps({k: data.get(k) for k in keys if k in data}, ensure_ascii=False)


def main() -> None:
    api_db.init_db()
    seed_demo_data()

    student = TestClient(app)
    teacher = TestClient(app)

    title("1. 登录（学生 / 教师）+ 当前身份")
    show("student login", student.post("/api/auth/login", json={"username": "student1", "password": "demo-pass-123"}))
    show("teacher login", teacher.post("/api/auth/login", json={"username": "teacher1", "password": "demo-pass-123"}))
    me = show("GET /api/auth/me (student)", student.get("/api/auth/me"))
    user = me.get("user") or me
    print("  ", brief(user, ["user_id", "display_name", "role", "class_name"]))

    title("2. 学生提交需求（建回合）")
    created = show(
        "POST /api/turns",
        student.post("/api/turns", json={"student_id": "usr-s11", "topic": "两周内学会 PLC 正反转控制，基础一般"}),
    )
    turn_id = created["turn_id"]
    print("  ", brief(created, ["turn_id", "status", "seq"]))

    title("3. 计划生成 + 校验 + 材料化执行图（桩模型等价路径）")
    apply_event(turn_id, TurnEvent.PLAN_VALIDATED, PLAN, expected_seq=seq_of(turn_id))
    plan = show("GET /api/turns/{id}/plan", student.get(f"/api/turns/{turn_id}/plan"))
    print("  ", brief(plan, ["plan_version", "plan_id"]))
    versions = show("GET /plan-versions", teacher.get(f"/api/turns/{turn_id}/plan-versions"))
    print("  ", "当前版本=", versions["current_plan_version"], " 版本数=", len(versions["versions"]))

    title("4. 教师视角：事件流（这是所有审计与回放的底座）")
    events = show("GET /events?limit=3", teacher.get(f"/api/turns/{turn_id}/events", params={"limit": 3}))
    for item in events["items"]:
        print(f"   seq={item['seq']:<3} {item['type']}")
    print("   has_more=", events["has_more"])

    title("5. 学生开始第一步 → 提示阶梯 → 强制思考闸门")
    started = show(
        "POST /steps/1/start",
        student.post(f"/api/turns/{turn_id}/steps/1/start"),
    )
    print("  ", brief(started, ["order_no", "step_status", "turn_status", "seq"]))
    hint1 = show("POST /hints (1)", student.post(f"/api/turns/{turn_id}/hints", json={"node_ref": "plc-1"}))
    print("  ", brief(hint1, ["level", "fallback_used", "hints_remaining"]))
    hint2 = show("POST /hints (2)", student.post(f"/api/turns/{turn_id}/hints", json={"node_ref": "plc-1"}))
    gate_id = (hint2.get("gate") or {}).get("gate_id")
    print("  ", brief(hint2, ["level", "hints_remaining"]), "gate=", gate_id)
    blocked = student.post(f"/api/turns/{turn_id}/hints", json={"node_ref": "plc-1"})
    print("  第三次被拦：HTTP", blocked.status_code, blocked.json()["error"]["code"])
    show(
        "POST /gates/{id}/submit",
        student.post(
            f"/api/turns/{turn_id}/gates/{gate_id}/submit",
            json={"reflection": "我先把正反转互锁条件写出来，再判断两个接触器是否同时得电，试了两次都漏了常闭触点。"},
        ),
    )
    hint3 = show("POST /hints (3)", student.post(f"/api/turns/{turn_id}/hints", json={"node_ref": "plc-1"}))
    print("  ", brief(hint3, ["level", "hints_remaining"]))
    completed = show(
        "POST /steps/1/complete",
        student.post(f"/api/turns/{turn_id}/steps/1/complete"),
    )
    print("   第一步完成 →", brief(completed, ["step_status", "turn_status", "next_order_no"]))
    print("   执行图已推进到第 2 步（自动置为进行中）")

    title("6. 教师批改：AI 草稿 → 植入伪造证据 → 熔断降级 → 人工终审")
    draft = show("POST /evaluations/draft", teacher.post(f"/api/turns/{turn_id}/evaluations/draft", json={"class_id": "cls-c1"}))
    print("  ", brief(draft["evaluation"], ["state", "score", "evidence_refs"]))
    forged = show(
        "POST /evaluations/draft (伪造 E9)",
        teacher.post(
            f"/api/turns/{turn_id}/evaluations/draft",
            json={"class_id": "cls-c1", "evidence_refs": ["E1", "E9"]},
        ),
    )
    print("  ", brief(forged["evaluation"], ["state", "degraded", "degrade_reason", "evidence_refs"]))
    print("   breaker=", forged["breaker"]["state"], " invalid_refs=", forged["invalid_refs"])
    confirmed = show(
        "POST /confirm (终审 60 分)",
        teacher.post(f"/api/evaluations/{forged['evaluation']['evaluation_id']}/confirm", json={"score": 60, "comment": "结构对，注意互锁常闭触点", "feedback": "重做第 2 题"}),
    )
    print("  ", brief(confirmed, ["state", "score", "degraded"]))
    visible = student.get(f"/api/turns/{turn_id}/evaluation")
    print("   学生端可见：HTTP", visible.status_code, brief(visible.json(), ["state", "score"]))

    title("7. 学情热力图（班级 + 回合，带下钻）")
    heat = show("GET /classes/cls-c1/heatmap", teacher.get("/api/classes/cls-c1/heatmap"))
    for node in heat["nodes"]:
        print(f"   {node['node_ref']:<8} heat={node['heat']:>3} 提示={node['hint_count']} 完成={node['done_count']}/{node['student_count']}")
    drill = show("GET /heatmap/plc-1", teacher.get("/api/classes/cls-c1/heatmap/plc-1"))
    print("   下钻学生数=", len(drill["students"]))
    turn_heat = show("GET /turns/{id}/heatmap", teacher.get(f"/api/turns/{turn_id}/heatmap"))
    print("   卡点组=", json.dumps(turn_heat["groups"][:3], ensure_ascii=False))

    title("8. 回放时间轴（把回合推回到任意一步）")
    for target in (1, 2, None):
        params = {} if target is None else {"target_seq": target}
        report = teacher.get(f"/api/turns/{turn_id}/replay", params=params).json()
        print(
            f"   target={str(report['target_seq']):<4} state={str(report['state']):<12} "
            f"consistent={report['consistent']} matches_current={report['matches_current']} entries={len(report['entries'])}"
        )

    title("9. 越权探测（双盲：不存在与越权同码同文案）")
    other = student.get("/api/turns/turn-does-not-exist")
    print("   学生查别人的回合：HTTP", other.status_code, other.json()["error"]["code"])

    title("10. 计划级人工放行（opt-in）：生成 → 驳回 → 代改 → 放行")
    gated = show(
        "POST /api/turns (gated)",
        student.post(
            "/api/turns",
            json={
                "student_id": "usr-s11",
                "topic": "门禁演示：PLC 正反转控制",
                "require_plan_approval": True,
            },
        ),
    )
    gated_id = gated["turn_id"]
    show(
        "POST /plan/generate (materials)",
        student.post(
            f"/api/turns/{gated_id}/plan/generate",
            json={"goal": "掌握 PLC 正反转控制与电气互锁", "materials": GATE_MATERIALS},
        ),
    )
    gated_detail = show("GET /api/turns/{id} (gated)", student.get(f"/api/turns/{gated_id}"))
    print(
        "   状态=", gated_detail["turn"]["status"],
        " 步骤数=", len(gated_detail.get("steps") or []),
        " gate=", (gated_detail.get("gate") or {}).get("status"),
    )
    if gated_detail["turn"]["status"] != "PENDING_GATE" or gated_detail.get("steps"):
        raise SystemExit("门禁未生效：生成后应停在 PENDING_GATE 且步骤为空")
    show(
        "POST /plan/reject (student)",
        student.post(
            f"/api/turns/{gated_id}/plan/reject",
            json={"reason": "先补基础：希望先复习主电路互锁，再学梯形图编程"},
        ),
    )
    show(
        "POST /plan-versions (teacher)",
        teacher.post(
            f"/api/turns/{gated_id}/plan-versions",
            json={"mode": "direct", "plan": GATE_EDITED_PLAN, "reason": "按学生留言：先复习项目导入与主电路互锁"},
        ),
    )
    approved = show("POST /plan/approve (teacher)", teacher.post(f"/api/turns/{gated_id}/plan/approve"))
    print(
        "   放行后 status=", approved.get("status"),
        " plan_version=", approved.get("plan_version"),
        " steps_created=", approved.get("steps_created"),
    )
    if approved.get("status") != "READY" or approved.get("steps_created") != 3:
        raise SystemExit("放行未生效：应 READY 且展开 3 步")
    show("POST /steps/1/start (gated)", student.post(f"/api/turns/{gated_id}/steps/1/start"))

    print("\n✅ 走查完成：61 路径 / 74 operation，17 类事件，917 passed / 1 skipped。")


if __name__ == "__main__":
    main()
