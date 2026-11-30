"""本地起一个 OpenAI 兼容桩服务，验证"生成计划"的真 HTTP 链路。

证明的边界：`/plan/generate` → `plan/generator.py` → `OpenAICompatHttpClient`
（真 HTTP 请求、真响应解析、重试与反馈）→ 结构/白名单校验 → 版本落库 →
执行图材料化。**不是**"真模型效果"，而是"真链路 + 桩服务"：没有 API key
也能复现计划生成链路，用来验收传输层与编排，不冒充模型能力。

用法:
    .venv/Scripts/python.exe scripts/verify_model_path.py
"""

from __future__ import annotations

import json
import os
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.chdir(ROOT)

PORT = 18099
DB = ".pytmp/verify_model_path.db"

# 只允许 nodes/dependencies：解析器对外层多余键按契约违规处理。
PLAN = {
    "nodes": [
        {"node_id": "n1", "node_ref": "kp-2.1", "title": "二次函数的图像"},
        {"node_id": "n2", "node_ref": "kp-2.2", "title": "顶点与对称轴"},
        {"node_id": "n3", "node_ref": "kp-2.3", "title": "最值与实际应用"},
    ],
    "dependencies": [
        {"from_node": "n1", "to_node": "n2"},
        {"from_node": "n2", "to_node": "n3"},
    ],
}


class _Handler(BaseHTTPRequestHandler):
    calls = 0

    def do_POST(self) -> None:  # noqa: N802 - http.server 约定
        length = int(self.headers.get("Content-Length", "0"))
        body = json.loads(self.rfile.read(length) or b"{}")
        _Handler.calls += 1
        if body.get("stream") is not False or not body.get("messages"):
            self.send_response(400)
            self.end_headers()
            return
        payload = {
            "model": "stub-model",
            "choices": [
                {
                    "message": {
                        "role": "assistant",
                        "content": json.dumps(PLAN, ensure_ascii=False),
                    },
                    "finish_reason": "stop",
                }
            ],
        }
        raw = json.dumps(payload).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def log_message(self, *args: object) -> None:
        return


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    server = ThreadingHTTPServer(("127.0.0.1", PORT), _Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()

    os.environ.update(
        {
            "DB_PATH": DB,
            "AUTH_COOKIE_SECRET": "0123456789abcdef0123456789abcdef",
            "AUTH_SESSION_TTL_SECONDS": "28800",
            "AUTH_COOKIE_SECURE": "0",
            "AUTH_SEED_ENABLED": "1",
            "AUTH_SEED_PASSWORD": "demo-pass-123",
            "PLAN_NODE_WHITELIST": "kp-2.1,kp-2.2,kp-2.3",
            "PLAN_MODEL_BASE_URL": f"http://127.0.0.1:{PORT}/v1",
            "PLAN_MODEL_API_KEY": "stub-key",
            "PLAN_MODEL_ID": "stub-model",
        }
    )
    if os.path.exists(DB):
        os.remove(DB)

    from fastapi.testclient import TestClient

    from api import db as api_db
    from api.auth.seed import seed_demo_data
    from api.main import app

    api_db.init_db()
    seed_demo_data()
    client = TestClient(app)
    client.post(
        "/api/auth/login",
        json={"username": "student1", "password": "demo-pass-123"},
    )

    failures: list[str] = []

    def check(name: str, ok: bool, detail: str = "") -> None:
        print(f"{'PASS' if ok else 'FAIL'} {name}" + ("" if ok else f"  <- {detail}"))
        if not ok:
            failures.append(name)

    turn = client.post(
        "/api/turns",
        json={"student_id": "usr-s11", "topic": "二次函数的图像"},
    )
    check("创建回合 → 201", turn.status_code == 201, turn.text[:200])
    turn_id = turn.json()["turn_id"]

    generated = client.post(
        f"/api/turns/{turn_id}/plan/generate",
        json={"goal": "两周内学会二次函数的图像与性质"},
    )
    check("生成计划 → 201", generated.status_code == 201, generated.text[:300])
    if generated.status_code == 201:
        body = generated.json()
        check("版本号 v1", body["plan_version"] == 1, str(body.get("plan_version")))
        check("节点数 3", len(body["plan"]["nodes"]) == 3, str(len(body["plan"]["nodes"])))
        check(
            "依赖数 2",
            len(body["plan"]["dependencies"]) == 2,
            str(len(body["plan"]["dependencies"])),
        )
    check("桩服务被调用", _Handler.calls >= 1, f"calls={_Handler.calls}")

    detail = client.get(f"/api/turns/{turn_id}").json()
    check("回合状态 READY", detail["turn"]["status"] == "READY", detail["turn"]["status"])
    orders = [step["order_no"] for step in detail["steps"]]
    check("执行图材料化 3 步", len(orders) == 3, str(len(orders)))
    check("步骤按拓扑序", orders == [1, 2, 3], str(orders))

    server.shutdown()
    print()
    if failures:
        print(f"FAILED {len(failures)}: {', '.join(failures)}")
        return 1
    print("ALL PASS（真 HTTP 链路 + 桩服务；不是真模型效果）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
