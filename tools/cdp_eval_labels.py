from __future__ import annotations
import base64, json, time, urllib.request, http.cookiejar
from pathlib import Path
from cdp_tutor_shot import CDP
BASE='http://127.0.0.1:9339'
tabs=json.loads(urllib.request.urlopen(BASE+'/json').read())
page=next((t for t in tabs if t.get('type')=='page' and '8080' in t.get('url','')),None)
if page is None:
    page=json.loads(urllib.request.urlopen(urllib.request.Request(BASE+'/json/new?url=about:blank',method='PUT')).read())
cdp=CDP(page['webSocketDebuggerUrl'])
for m in ('Page.enable','Runtime.enable','Network.enable'): cdp.call(m)
cdp.call('Emulation.setDeviceMetricsOverride',{'width':1440,'height':900,'deviceScaleFactor':1,'mobile':False})
cdp.call('Page.navigate',{'url':'http://127.0.0.1:8080/#/login'}); time.sleep(1.2)
base='http://127.0.0.1:8080'
# login via node fetch so cookie lands in browser
print('login', cdp.eval("fetch('/api/auth/login',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({username:'teacher1',password:'ChangeMe!2026'})}).then(r=>r.status)"))
cdp.call('Page.navigate',{'url':'http://127.0.0.1:8080/#/teacher/evaluations'}); time.sleep(2)
print('buttons', cdp.eval("[...document.querySelectorAll('button')].map(b=>b.innerText.trim()).filter(Boolean).slice(0,20).join('|')"))
# click first 查看 in table
print('click', cdp.eval("(()=>{const b=[...document.querySelectorAll('button')].find(x=>x.innerText.trim()==='审核'); if(!b) return 'none'; b.click(); return 'ok';})()"))
time.sleep(1.5)
body=cdp.eval('document.body.innerText')
print('has', {k:(k in body) for k in ['证据 1','证据 2','待完成','kp-2','PENDING','E1 ·','AI 草稿']})
print('head', body.replace('\n',' | ')[:500])
shot=cdp.call('Page.captureScreenshot',{'format':'png'})
Path('qa-frontend-v2/teacher-eval-labels.png').write_bytes(base64.b64decode(shot['data']))
print('saved')
