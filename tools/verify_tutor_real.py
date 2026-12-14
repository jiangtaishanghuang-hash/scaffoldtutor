"""Real-model smoke: create turn -> plan -> tutor chat via HTTP TestClient."""
from __future__ import annotations

import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

for line in Path('deploy/.env').read_text(encoding='utf-8').splitlines():
    line = line.strip()
    if not line or line.startswith('#') or '=' not in line:
        continue
    key, value = line.split('=', 1)
    os.environ.setdefault(key.strip(), value.strip())

db_path = Path('tutor-real.db').resolve()
db_path.unlink(missing_ok=True)
os.environ['DB_PATH'] = str(db_path)
os.environ['AUTH_SEED_PASSWORD'] = 'demo-pass-123'
os.environ['AUTH_COOKIE_SECRET'] = 't' * 40
os.environ['AUTH_COOKIE_SECURE'] = '0'

from fastapi.testclient import TestClient  # noqa: E402
from api.main import app  # noqa: E402

with TestClient(app) as client:
    login = client.post('/api/auth/login', json={'username': 'student1', 'password': 'demo-pass-123'})
    assert login.status_code == 200, login.text
    created = client.post(
        '/api/turns', json={'student_id': 'usr-s11', 'topic': '二次函数图像'}
    )
    assert created.status_code == 201, created.text
    turn_id = created.json()['turn_id']
    t0 = time.perf_counter()
    plan = client.post(
        f'/api/turns/{turn_id}/plan/generate',
        json={
            'goal': '理解二次函数图像与顶点',
            'materials': [
                {'node_ref': 'kp-2.1', 'title': '二次函数基础与图像'},
                {'node_ref': 'kp-2.2', 'title': '顶点、对称轴与最值'},
            ],
        },
    )
    plan_ms = round((time.perf_counter() - t0) * 1000)
    assert plan.status_code == 201, plan.text
    t1 = time.perf_counter()
    chat = client.post(
        f'/api/turns/{turn_id}/assistant/chat',
        json={
            'message': '为什么要先看图像，再看顶点？',
            'history': [
                {'role': 'user', 'content': '我卡在图像'},
                {'role': 'assistant', 'content': '先看开口方向。'},
            ],
        },
    )
    chat_ms = round((time.perf_counter() - t1) * 1000)
    print('login', login.status_code)
    print('turn', turn_id)
    print('plan', plan.status_code, plan.json().get('plan_version'), plan.json().get('plan_source'), f'{plan_ms}ms')
    print('chat', chat.status_code, chat.json().get('node_ref'), chat.json().get('model_id'), f'{chat_ms}ms')
    print('reply', (chat.json().get('reply') or '')[:240].replace('\n', ' '))
    print('suggestions', chat.json().get('suggestions'))
    if chat.status_code != 200:
        raise SystemExit(chat.text)
