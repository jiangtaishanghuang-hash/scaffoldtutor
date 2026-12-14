from __future__ import annotations
import base64, json, sys, time, urllib.request
from pathlib import Path
sys.path.insert(0,'tools')
from cdp_tutor_shot import CDP, read_env_password
BASE='http://127.0.0.1:9336'
created=json.loads(urllib.request.urlopen(urllib.request.Request(BASE+'/json/new?url=about:blank',method='PUT')).read())
cdp=CDP(created['webSocketDebuggerUrl'])
for m in ('Page.enable','Runtime.enable','Network.enable'): cdp.call(m)
cdp.call('Emulation.setDeviceMetricsOverride',{'width':1440,'height':900,'deviceScaleFactor':1,'mobile':False})
cdp.call('Page.navigate',{'url':'http://127.0.0.1:8080/plan/today'}); time.sleep(1.5)
print('login', cdp.eval("fetch('/api/auth/login',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({username:'student1',password:"+json.dumps(read_env_password())+"})}).then(r=>r.status)"))
for view in ('today','week','advice','feedback'):
    cdp.call('Page.navigate',{'url':f'http://127.0.0.1:8080/plan/{view}'}); time.sleep(1.8)
    body=cdp.eval('document.body.innerText')
    checks={
      'today': ['今日学习任务','最近学习','打卡'],
      'week': ['本周学习计划','新建学习计划'],
      'advice': ['AI 学习建议'],
      'feedback': ['教师反馈'],
    }[view]
    print(view, 'hash', cdp.eval('location.hash'), 'checks', {c:(c in body) for c in checks}, 'pref', '学习偏好' in body)
    shot=cdp.call('Page.captureScreenshot',{'format':'png'})
    Path(f'qa-frontend-v2/plan-{view}.png').write_bytes(base64.b64decode(shot['data']))
print('saved')
