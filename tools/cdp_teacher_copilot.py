from __future__ import annotations
import base64, json, sys, time, urllib.request
from pathlib import Path
sys.path.insert(0, 'tools')
from cdp_tutor_shot import CDP, read_env_password

PORT=9341
created=json.loads(urllib.request.urlopen(urllib.request.Request(f'http://127.0.0.1:{PORT}/json/new?url=about:blank',method='PUT')).read())
cdp=CDP(created['webSocketDebuggerUrl'])
for m in ('Page.enable','Runtime.enable','Network.enable'): cdp.call(m)
cdp.call('Emulation.setDeviceMetricsOverride',{'width':1440,'height':900,'deviceScaleFactor':1,'mobile':False})
cdp.call('Page.navigate',{'url':'http://127.0.0.1:8080/#/login'}); time.sleep(1.5)
pw=read_env_password()
print('login', cdp.eval("fetch('/api/auth/login',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({username:'teacher1',password:"+json.dumps(pw)+"})}).then(r=>r.status)"))
cdp.call('Page.navigate',{'url':'http://127.0.0.1:8080/#/teacher/classes'}); time.sleep(2.5)

def click_text(text, tag='button'):
    return cdp.eval("(()=>{const e=[...document.querySelectorAll("+json.dumps(tag)+")].find(x=>x.innerText.trim().includes("+json.dumps(text)+")); if(!e)return false; e.click(); return true})()")

print('detail', click_text('查看详情'))
time.sleep(1.5)
print('report tab', click_text('班级周报'))
time.sleep(1.5)
print('ai report', click_text('生成 AI 分析'))
time.sleep(28)
print('report text', cdp.eval("document.body.innerText").replace('\n',' | ')[:500])
shot=cdp.call('Page.captureScreenshot',{'format':'png'})
Path('qa-frontend-v2/teacher-ai-report.png').write_bytes(base64.b64decode(shot['data']))

print('lesson', click_text('生成 AI 备课单'))
time.sleep(28)
print('lesson text', cdp.eval("document.body.innerText").replace('\n',' | ')[:500])
shot=cdp.call('Page.captureScreenshot',{'format':'png'})
Path('qa-frontend-v2/teacher-ai-lesson.png').write_bytes(base64.b64decode(shot['data']))

print('heat tab', click_text('认知热力'))
time.sleep(1.5)
print('heat cells', cdp.eval("document.querySelectorAll('.heat-cell,.heatmap__cell,.heatmap-cell').length"))
print('heat html', cdp.eval("document.querySelector('.drawer, .tch-drawer')?.innerText").replace('\n',' | ')[:400] if False else '')
shot=cdp.call('Page.captureScreenshot',{'format':'png'})
Path('qa-frontend-v2/teacher-heatmap.png').write_bytes(base64.b64decode(shot['data']))
print('saved')
