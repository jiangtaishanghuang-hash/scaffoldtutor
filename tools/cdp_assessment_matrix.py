from __future__ import annotations
import base64, json, time, urllib.request
from pathlib import Path
from cdp_tutor_shot import CDP

PORT=9223
BASE=f'http://127.0.0.1:{PORT}'
TURN='4e048b4e-da4b-41d6-817e-f678422b0b7b'
OUT=Path('qa-frontend-v2/student-assessment-matrix.png')

def pw():
    for line in Path('deploy/.env').read_text(encoding='utf-8').splitlines():
        if line.startswith('AUTH_SEED_PASSWORD='):
            return line.split('=',1)[1].strip().strip('"').strip("'")
    raise SystemExit('no password')

created=json.loads(urllib.request.urlopen(urllib.request.Request(BASE+'/json/new?url=about:blank',method='PUT')).read())
cdp=CDP(created['webSocketDebuggerUrl'])
for m in ('Page.enable','Runtime.enable','Network.enable'):
    cdp.call(m)
cdp.call('Emulation.setDeviceMetricsOverride',{'width':1440,'height':900,'deviceScaleFactor':1,'mobile':False})
cdp.call('Network.clearBrowserCookies')
cdp.call('Page.navigate',{'url':'http://127.0.0.1:8080/#/login'})
time.sleep(1.8)
print('login', cdp.eval("fetch('/api/auth/login',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({username:'student1',password:"+json.dumps(pw())+"})}).then(r=>r.status)"))
cdp.call('Page.navigate',{'url':f'http://127.0.0.1:8080/#/stream/{TURN}'})
time.sleep(5.5)
cdp.eval('window.scrollTo(0, 520)')
time.sleep(1)
print('state', cdp.eval("(()=>{const t=document.body.innerText;return {assess:t.includes('先说你的起点'),empty:t.includes('暂无匹配前测'),parabola:t.includes('抛物线'),head:t.slice(0,180)}})()"))
shot=cdp.call('Page.captureScreenshot',{'format':'png','captureBeyondViewport':False})
OUT.parent.mkdir(parents=True,exist_ok=True); OUT.write_bytes(base64.b64decode(shot['data']))
print('saved',OUT)
