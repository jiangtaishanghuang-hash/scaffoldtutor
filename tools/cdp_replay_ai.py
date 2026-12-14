"""Replay page QA: plan journey + plan-scoped AI chat."""
from __future__ import annotations
import base64, json, time, urllib.request
from pathlib import Path
from cdp_tutor_shot import CDP

PORT = 9333
TURN = "6ed9fbfb-585b-49fc-b3d1-dfb7415129ef"
BASE = f"http://127.0.0.1:{PORT}"

def pw() -> str:
    for line in Path("deploy/.env").read_text(encoding="utf-8").splitlines():
        if line.startswith("AUTH_SEED_PASSWORD="):
            return line.split("=", 1)[1].strip().strip('"').strip("'")
    raise SystemExit("no password")

created = json.loads(urllib.request.urlopen(urllib.request.Request(f"{BASE}/json/new?url=about:blank", method="PUT")).read())
cdp = CDP(created["webSocketDebuggerUrl"])
for method in ("Page.enable", "Runtime.enable", "Network.enable"):
    cdp.call(method)
cdp.call("Emulation.setDeviceMetricsOverride", {"width": 1440, "height": 900, "deviceScaleFactor": 1, "mobile": False})
cdp.call("Page.navigate", {"url": "http://127.0.0.1:8080/#/login"})
time.sleep(1.8)
print("login", cdp.eval("fetch('/api/auth/login',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({username:'student1',password:" + json.dumps(pw()) + "})}).then(r=>r.status)"))
print("steps", cdp.eval(f"fetch('/api/turns/{TURN}/steps').then(r=>r.status)"))
entry = json.dumps([{"turnId": TURN, "topic": "二次函数图像", "createdAt": "2026-12-13T12:00:00.000Z", "learningMode": "class"}], ensure_ascii=False)
cdp.eval(f"localStorage.setItem('scaffoldtutor.recentTurns.v1', {json.dumps(entry)})")
cdp.call("Page.navigate", {"url": "http://127.0.0.1:8080/#/replay"})
time.sleep(3.0)
print("hash", cdp.eval("location.hash"))
print("has", json.dumps(cdp.eval("({journey:document.body.innerText.includes('计划路程'),chat:document.body.innerText.includes('AI 对话'),tutor:document.body.innerText.includes('AI 学习助手'),planTitle:document.body.innerText.includes('计划 · 二次函数图像')})"), ensure_ascii=True))
print("head", cdp.eval("document.body.innerText").replace("\n", " | ")[:1000])
print("layout", cdp.eval("(()=>{const e=document.querySelector('.replay-layout');const d=document.querySelector('.replay-detail');return {display:getComputedStyle(e).display,cols:getComputedStyle(e).gridTemplateColumns,detail:d.getBoundingClientRect().width,sw:!!navigator.serviceWorker.controller}})()"))
print("scroll", cdp.eval("(()=>{const t=document.querySelector('.tutor');if(!t)return 'no-tutor';t.scrollIntoView({block:'center'});return 'ok'})()"))
time.sleep(0.8)
shot = cdp.call("Page.captureScreenshot", {"format": "png"})
Path("qa-frontend-v2/student-replay-ai.png").write_bytes(base64.b64decode(shot["data"]))
print("saved qa-frontend-v2/student-replay-ai.png")
