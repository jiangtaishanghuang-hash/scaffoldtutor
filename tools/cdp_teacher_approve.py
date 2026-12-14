"""Open teacher approve dialog and verify node list."""
from __future__ import annotations
import base64, json, time, urllib.request
from pathlib import Path
from cdp_tutor_shot import CDP

PORT=9333; BASE=f"http://127.0.0.1:{PORT}"
def pw():
    for l in Path('deploy/.env').read_text(encoding='utf-8').splitlines():
        if l.startswith('AUTH_SEED_PASSWORD='):
            return l.split('=',1)[1].strip().strip('"').strip("'")
    raise SystemExit('no pw')
page=json.loads(urllib.request.urlopen(urllib.request.Request(f"{BASE}/json/new?url=about:blank",method='PUT')).read())
cdp=CDP(page['webSocketDebuggerUrl'])
for m in ('Page.enable','Runtime.enable','Network.enable'): cdp.call(m)
cdp.call('Emulation.setDeviceMetricsOverride',{'width':1440,'height':900,'deviceScaleFactor':1,'mobile':False})
cdp.call('Page.navigate',{'url':'http://127.0.0.1:8080/#/login'})
time.sleep(1.5)
print('login',cdp.eval("fetch('/api/auth/login',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({username:'teacher1',password:"+json.dumps(pw())+"})}).then(r=>r.status)"))
cdp.call('Page.navigate',{'url':'http://127.0.0.1:8080/#/teacher/plans'})
time.sleep(3)
print('count',cdp.eval("document.querySelectorAll('.tch-btn--text').length"))
print('click',cdp.eval("(()=>{const b=[...document.querySelectorAll('button')].find(x=>x.textContent.trim()==='放行');if(!b)return 'no';b.click();return 'ok'})()"))
time.sleep(1.2)
print('dialog',cdp.eval("(()=>{const d=document.querySelector('.van-dialog');return d?d.innerText:'no-dialog'})()"))
shot=cdp.call('Page.captureScreenshot',{'format':'png'})
Path('qa-frontend-v2/teacher-approve-dialog.png').write_bytes(base64.b64decode(shot['data']))
print('saved')
