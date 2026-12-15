"""一键走查：计划级人工门禁（真实 HTTP + 真实 DB + 真实事件内核）。

用法：
    TMP="D:/桌面/未知/.pytmp" TEMP="D:/桌面/未知/.pytmp" \\
    PYTHONPATH=".pytest-shim" .venv/Scripts/python.exe scripts/demo_gate_walkthrough.py

链路（全部走 HTTP，不手工改库）：
    登录 → 学生建「需教师放行」回合 → 资料模式生成计划 → 停在 PENDING_GATE
    → 学生驳回并留言 → 教师代改 v3 → 教师放行 → 回合 READY 且执行图首次展开
    → 学生开始第 1 步。

说明：
- 课程资料（materials）是显式的无密钥路径；若本机配置了模型 key，
  生成会先走模型，失败才降级资料模式，链路依然成立。
- 每次运行重建 `.pytmp/gate-walkthrough.db`，可反复执行。
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

DB_FILE = ROOT / ".pytmp" / "gate-walkthrough.db"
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

MATERIALS = [
    {"node_ref": "plc-1", "title": "PLC 基础与正反转控制项目导入"},
    {"node_ref": "plc-2", "title": "正反转主电路与电气互锁原理"},
    {"node_ref": "plc-3", "title": "PLC 正反转控制梯形图编程"},
]

EDITED_PLAN = {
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
    print(f"  {label:<40} HTTP {response.status_code}")
    if response.status_code >= 400:
        print(f"    error={json.dumps(payload, ensure_ascii=False)}")
    return payload


def expect(response, status: int, label: str) -> dict:
    payload = response.json()
    if response.status_code != status:
        raise SystemExit(
            f"{label}: 期望 HTTP {status}，实际 {response.status_code}："
            f"{json.dumps(payload, ensure_ascii=False)}"
        )
    print(f"  {label:<40} HTTP {response.status_code}")
    return payload


def main() -> None:
    api_db.init_db()
    seed_demo_data()

    student = TestClient(app)
    teacher = TestClient(app)

    title("1. 登录（学生 / 教师）")
    expect(
        student.post(
            "/api/auth/login",
            json={"username": "student1", "password": "demo-pass-123"},
        ),
        200,
        "student login",
    )
    expect(
        teacher.post(
            "/api/auth/login",
            json={"username": "teacher1", "password": "demo-pass-123"},
        ),
        200,
        "teacher login",
    )

    title("2. 学生建「需教师放行」回合")
    created = expect(
        student.post(
            "/api/turns",
            json={
                "student_id": "usr-s11",
                "topic": "PLC 正反转控制（门禁演示）",
                "require_plan_approval": True,
            },
        ),
        201,
        "POST /api/turns (gated)",
    )
    turn_id = created["turn_id"]
    print(f"   turn_id = {turn_id}")

    title("3. 资料模式生成计划：应停在待确认，且不展开步骤")
    generated = expect(
        student.post(
            f"/api/turns/{turn_id}/plan/generate",
            json={"goal": "掌握 PLC 正反转控制与电气互锁", "materials": MATERIALS},
        ),
        201,
        "POST /plan/generate",
    )
    print(
        f"   plan_version={generated.get('plan_version')} "
        f"plan_source={generated.get('plan_source')}"
    )

    detail = expect(
        student.get(f"/api/turns/{turn_id}"), 200, "GET /api/turns/{id} (gated)"
    )
    turn = detail["turn"]
    if turn["status"] != "PENDING_GATE":
        raise SystemExit(f"门禁未生效：状态为 {turn['status']}")
    if detail.get("steps"):
        raise SystemExit("门禁回合不应在放行前展开步骤")
    if not detail.get("gate") or detail["gate"]["status"] != "PENDING_GATE":
        raise SystemExit(f"缺少待确认 gate：{detail.get('gate')}")
    print("   ✓ status=PENDING_GATE，steps 为空，gate 待确认")

    title("4. 学生驳回并留言（版本指针不动）")
    rejected = expect(
        student.post(
            f"/api/turns/{turn_id}/plan/reject",
            json={"reason": "先补基础：希望先复习主电路互锁，再学梯形图编程"},
        ),
        200,
        "POST /plan/reject",
    )
    print(f"   next_action={rejected.get('next_action')}")

    versions = expect(
        teacher.get(f"/api/turns/{turn_id}/plan-versions"),
        200,
        "GET /plan-versions (teacher)",
    )
    print(f"   versions={[(v['version'], v['status'], v.get('content_state')) for v in versions['versions']]}")

    title("5. 教师代改 v3（调整顺序与标题）")
    edited = expect(
        teacher.post(
            f"/api/turns/{turn_id}/plan-versions",
            json={
                "mode": "direct",
                "plan": EDITED_PLAN,
                "reason": "按学生留言：先复习项目导入与主电路互锁",
            },
        ),
        201,
        "POST /plan-versions (teacher)",
    )
    print(f"   v{edited['version']} status={edited['status']}")

    title("6. 教师放行：READY + 首次展开执行图")
    approved = expect(
        teacher.post(f"/api/turns/{turn_id}/plan/approve"),
        200,
        "POST /plan/approve (teacher)",
    )
    print(
        f"   status={approved['status']} plan_version={approved['plan_version']} "
        f"steps_created={approved['steps_created']}"
    )

    detail = expect(
        student.get(f"/api/turns/{turn_id}"), 200, "GET /api/turns/{id} (approved)"
    )
    turn = detail["turn"]
    steps = detail.get("steps") or []
    if turn["status"] != "READY":
        raise SystemExit(f"放行后状态应为 READY，实际 {turn['status']}")
    if len(steps) != 3:
        raise SystemExit(f"执行图应展开 3 步，实际 {len(steps)}")
    print(f"   ✓ status=READY，steps={[s['order_no'] for s in steps]}")

    title("7. 学生开始第 1 步")
    started = expect(
        student.post(f"/api/turns/{turn_id}/steps/1/start"),
        200,
        "POST /steps/1/start",
    )
    print(f"   step_status={started.get('status')}")

    print("\n✅ 门禁主链走查通过：生成 → 待确认 → 驳回 → 代改 → 放行 → 执行")
    print(f"   DB: {DB_FILE}")


if __name__ == "__main__":
    main()
