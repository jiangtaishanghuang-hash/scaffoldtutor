from __future__ import annotations
import base64, json, sys, time, urllib.request
from pathlib import Path
sys.path.insert(0,'tools')
from cdp_tutor_shot import CDP, read_env_password
BASE='http://127.0.0.1:9339'
created=json.loads(urllib.request.urlopen(urllib.request.Request(BASE+'/json/new?url=about:blank',method='PUT')).read())
cdp=CDP(created['webSocketDebuggerUrl'])
for m in ('Page.enable','Runtime.enable'): cdp.call(m)
cdp.call('Emulation.setDeviceMetricsOverride',{'width':1440,'height':900,'deviceScaleFactor':1,'mobile':False})
cdp.call('Page.navigate',{'url':'http://127.0.0.1:8080/#/login'}); time.sleep(1.2)
pw=read_env_password()
print('login', cdp.eval("fetch('/api/auth/login',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({username:'student1',password:"+json.dumps(pw)+"})}).then(r=>r.status)"))
cdp.call('Page.navigate',{'url':'http://127.0.0.1:8080/#/profile'}); time.sleep(2.5)
print('collapsed', cdp.eval("!!document.querySelector('.profile-pref__summary')"), cdp.eval("document.querySelectorAll('.profile-pref__factor').length"), cdp.eval("document.querySelector('.profile-pref__edit')?.innerText"))
shot=cdp.call('Page.captureScreenshot',{'format':'png'})
Path('qa-frontend-v2/student-pref-collapsed.png').write_bytes(base64.b64decode(shot['data']))
cdp.eval("document.querySelector('.profile-pref__edit')?.click()"); time.sleep(0.8)
print('modal', cdp.eval("!!document.querySelector('.pref-editor__panel')"), cdp.eval("[...document.querySelectorAll('.pref-editor__body .st-field__label')].map(e=>e.innerText).join(' / ')"))
shot=cdp.call('Page.captureScreenshot',{'format':'png'})
Path('qa-frontend-v2/student-pref-modal.png').write_bytes(base64.b64decode(shot['data']))
print('saved')
