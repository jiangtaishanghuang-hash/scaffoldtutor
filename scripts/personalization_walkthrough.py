"""一键走查偏好、教师审核和学生个性化路径（真实 HTTP + SQLite）。

运行：.venv/Scripts/python.exe scripts/personalization_walkthrough.py

脚本只用演示种子账号与 HTTP 接口写数据，不手工 SQL 造业务状态。
每次运行会重建 .pytmp/personalization-walkthrough.db。
"""

from __future__ import annotations

import json
import os
import atexit
import socket
import subprocess
import sys
import time
from pathlib import Path

import httpx

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

DB_FILE = ROOT / ".pytmp" / "personalization-walkthrough.db"
os.environ.setdefault("AUTH_COOKIE_SECRET", "0123456789abcdef0123456789abcdef")
os.environ.setdefault("AUTH_SESSION_TTL_SECONDS", "28800")
os.environ.setdefault("AUTH_COOKIE_SECURE", "0")
os.environ.setdefault("AUTH_SEED_ENABLED", "1")
os.environ.setdefault("AUTH_SEED_PASSWORD", "demo-pass-123")
os.environ["DB_PATH"] = str(DB_FILE)

if DB_FILE.exists():
    DB_FILE.unlink()
DB_FILE.parent.mkdir(parents=True, exist_ok=True)

from api import db as api_db  # noqa: E402
from api.auth.seed import seed_demo_data  # noqa: E402

MATERIALS = [
    {"node_ref": "kp-2.1", "title": "二次函数定义与图像"},
    {"node_ref": "kp-2.2", "title": "开口方向与顶点"},
    {"node_ref": "kp-2.3", "title": "最值与实际应用"},
]


def expect(response, status: int, label: str) -> dict:
    payload = response.json()
    if response.status_code != status:
        raise SystemExit(
            f"{label}: 期望 HTTP {status}，实际 {response.status_code}："
            f"{json.dumps(payload, ensure_ascii=False)}"
        )
    print(f"  {label:<42} HTTP {response.status_code}")
    return payload


def login(client: httpx.Client, username: str) -> None:
    expect(
        client.post(
            "/api/auth/login",
            json={"username": username, "password": "demo-pass-123"},
        ),
        200,
        f"{username} 登录",
    )


def create_ready_turn(
    client: httpx.Client, username: str, student_id: str, topic: str
) -> str:
    login(client, username)
    turn = expect(
        client.post(
            "/api/turns",
            json={"student_id": student_id, "topic": topic, "require_plan_approval": True},
        ),
        201,
        "学生创建待教师确认的回合",
    )
    turn_id = turn["turn_id"]
    generated = expect(
        client.post(
            f"/api/turns/{turn_id}/plan/generate",
            json={"goal": topic, "materials": MATERIALS},
        ),
        201,
        "学生按课程资料生成计划",
    )
    print(f"    计划来源={generated['plan_source']}，版本=v{generated['plan_version']}")
    login(client, "teacher1")
    approved = expect(
        client.post(f"/api/turns/{turn_id}/plan/approve"),
        200,
        "教师放行基础计划",
    )
    if approved["status"] != "READY":
        raise SystemExit(f"基础计划放行后状态应为 READY：{approved['status']}")
    login(client, username)
    return turn_id


def save_demo_preferences(client: httpx.Client) -> None:
    print("\n▶ 两名学生保存不同学习偏好")
    login(client, "student1")
    first_pref = expect(
        client.put(
            "/api/preferences",
            json={
                "explanation_style": "examples_first",
                "session_minutes": 30,
                "learning_goal": "先通过例题理解二次函数顶点",
            },
        ),
        200,
        "学生 1 保存偏好",
    )
    login(client, "student2")
    second_pref = expect(
        client.put(
            "/api/preferences",
            json={
                "explanation_style": "concise",
                "session_minutes": 15,
                "learning_goal": "快速复习二次函数基础",
            },
        ),
        200,
        "学生 2 保存偏好",
    )
    print(
        "    学生 1：",
        first_pref["explanation_style"],
        first_pref["session_minutes"],
        "分钟；学生 2：",
        second_pref["explanation_style"],
        second_pref["session_minutes"],
        "分钟",
    )


def main() -> None:
    api_db.init_db()
    seed_demo_data()
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = int(probe.getsockname()[1])
    server_log_path = DB_FILE.with_name("personalization-uvicorn.log")
    server_log = server_log_path.open("w", encoding="utf-8")
    server_process = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "uvicorn",
            "api.main:app",
            "--host",
            "127.0.0.1",
            "--port",
            str(port),
            "--log-level",
            "warning",
        ],
        cwd=ROOT,
        env=os.environ.copy(),
        stdout=server_log,
        stderr=subprocess.STDOUT,
    )
    deadline = time.monotonic() + 15
    client = httpx.Client(base_url=f"http://127.0.0.1:{port}", timeout=15)
    while time.monotonic() < deadline:
        if server_process.poll() is not None:
            break
        try:
            if client.get("/health").status_code == 200:
                break
        except httpx.ConnectError:
            pass
        time.sleep(0.05)
    else:
        log_text = server_log_path.read_text("utf-8", errors="replace")
        server_process.terminate()
        client.close()
        server_log.close()
        raise SystemExit(f"本地 Uvicorn 未能在 15 秒内启动：\n{log_text}")
    if server_process.poll() is not None:
        log_text = server_log_path.read_text("utf-8", errors="replace")
        client.close()
        server_log.close()
        raise SystemExit(f"本地 Uvicorn 启动失败：\n{log_text}")

    print("\n▶ 登录演示账号")
    atexit.register(client.close)
    def stop_server() -> None:
        if server_process.poll() is None:
            server_process.terminate()
            try:
                server_process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                server_process.kill()
        server_log.close()

    atexit.register(stop_server)
    login(client, "student1")
    save_demo_preferences(client)

    print("\n▶ 学生 1：产生卡点证据 → 教师审核 → 学生查看路径")
    first_turn = create_ready_turn(
        client, "student1", "usr-s11", "二次函数（偏好与路径演示）"
    )
    expect(
        client.post(f"/api/turns/{first_turn}/steps/1/start"),
        200,
        "学生 1 开始第 1 步",
    )
    hint1 = expect(
        client.post(f"/api/turns/{first_turn}/hints", json={"node_ref": "kp-2.1"}),
        200,
        "学生 1 请求第 1 级提示",
    )
    hint2 = expect(
        client.post(f"/api/turns/{first_turn}/hints", json={"node_ref": "kp-2.1"}),
        200,
        "学生 1 请求第 2 级提示",
    )
    gate_id = (hint2.get("gate") or {}).get("gate_id")
    if not gate_id:
        raise SystemExit("第 2 级提示后应创建思考闸门")
    expect(
        client.post(
            f"/api/turns/{first_turn}/gates/{gate_id}/submit",
            json={"reflection": "我先找顶点坐标，再把图像大致画出来检查。"},
        ),
        200,
        "学生 1 提交自己的思路",
    )
    hint3 = expect(
        client.post(f"/api/turns/{first_turn}/hints", json={"node_ref": "kp-2.1"}),
        200,
        "学生 1 请求第 3 级提示",
    )
    print(f"    提示级别：{hint1['level']} → {hint2['level']} → {hint3['level']}")

    login(client, "teacher1")
    proposal1 = expect(
        client.post(f"/api/turns/{first_turn}/path/adjustments"),
        201,
        "教师根据学生 1 的证据生成路径草案",
    )
    action1 = {item["node_ref"]: item["action"] for item in proposal1["actions"]}
    if action1.get("kp-2.1") != "review":
        raise SystemExit(f"学生 1 的卡点应得到 review 建议：{action1}")
    if proposal1["preference_snapshot"].get("explanation_style") != "examples_first":
        raise SystemExit("路径草案没有冻结学生 1 的讲解偏好")
    print("    kp-2.1 建议=先复习；草案已保存学生 1 的偏好快照")

    login(client, "student1")
    before = expect(
        client.get(f"/api/turns/{first_turn}"),
        200,
        "学生 1 查看审核前的当前执行图",
    )
    step_ids_before = [step["step_id"] for step in before["steps"]]
    login(client, "teacher1")
    decision = expect(
        client.post(
            f"/api/path/adjustments/{proposal1['adjustment_id']}/approve",
            json={"note": "按提示证据补充复习步骤"},
        ),
        200,
        "教师批准路径草案",
    )
    if decision["state"] != "approved":
        raise SystemExit(f"路径审核结果不是 approved：{decision['state']}")
    login(client, "student1")
    student_path = expect(
        client.get(f"/api/turns/{first_turn}/path/adjustments"),
        200,
        "学生 1 读取已批准路径",
    )
    if not student_path["items"] or student_path["items"][0]["state"] != "approved":
        raise SystemExit("学生端没有读到教师已批准的路径")
    after = expect(
        client.get(f"/api/turns/{first_turn}"),
        200,
        "学生 1 刷新执行图",
    )
    if [step["step_id"] for step in after["steps"]] != step_ids_before:
        raise SystemExit("RUNNING 回合批准路径时不应重建正在执行的步骤")
    print(
        f"    当前执行版本=v{after['turn']['plan_version']}；活动步骤保留，"
        "新路径等待安全边界生效"
    )

    expect(
        client.get(f"/api/turns/{first_turn}/progress"),
        200,
        "学生 1 读取个人学情画像",
    )
    expect(
        client.get(f"/api/turns/{first_turn}/submissions"),
        200,
        "学生 1 读取可导出的提交记录",
    )

    print("\n▶ 学生 2：无卡点证据，教师得到不同建议")
    second_turn = create_ready_turn(
        client, "student2", "usr-s12", "二次函数（无过程证据对照）"
    )
    login(client, "teacher1")
    proposal2 = expect(
        client.post(f"/api/turns/{second_turn}/path/adjustments"),
        201,
        "教师根据学生 2 的证据生成路径草案",
    )
    action2 = {item["node_ref"]: item["action"] for item in proposal2["actions"]}
    if action2.get("kp-2.1") != "normal":
        raise SystemExit(f"未开始且无卡点证据时应沿课程计划继续：{action2}")
    if proposal2["preference_snapshot"].get("explanation_style") != "concise":
        raise SystemExit("路径草案没有冻结学生 2 的讲解偏好")
    if action1["kp-2.1"] == action2["kp-2.1"]:
        raise SystemExit("两名学生的差异化路径没有体现出来")
    print("    学生 1 kp-2.1=review；学生 2 kp-2.1=normal")

    print("\n✅ 个性化闭环走查通过：偏好 → 证据 → 草案 → 教师审核 → 学生查看/画像")
    print("   个人 CSV 可在学生“我的”页点击“导出个人学习 CSV”下载。")
    print(f"   本地演示库：{DB_FILE}")


if __name__ == "__main__":
    main()
