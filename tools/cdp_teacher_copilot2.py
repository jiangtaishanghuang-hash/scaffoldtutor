from __future__ import annotations
import base64, json, sys, time, urllib.request
from pathlib import Path
sys.path.insert(0,'tools')
from cdp_tutor_shot import CDP, read_env_password
PORT=9342
created=json.loads(urllib.request.urlopen(urllib.request.Request(f'http://127.0.0.1:{PORT}/json/new?url=about:blank',method='PUT')).read())
cdp=CDP(created['webSocketDebuggerUrl'])
for m in ('Page.enable','Runtime.enable'): cdp.call(m)
cdp.call('Emulation.setDeviceMetricsOverride',{'width':1440,'height':900,'deviceScaleFactor':1,'mobile':False})
cdp.call('Page.navigate',{'url':'http://127.0.0.1:8080/#/login'}); time.sleep(1.5)
pw=read_env_password(); print('login',cdp.eval("fetch('/api/auth/login',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({username:'teacher1',password:"+json.dumps(pw)+"})}).then(r=>r.status)"))
cdp.call('Page.navigate',{'url':'http://127.0.0.1:8080/#/teacher/classes'}); time.sleep(2.5)
def click(text):
    return cdp.eval("(()=>{const e=[...document.querySelectorAll('button')].find(x=>x.innerText.trim().includes("+json.dumps(text)+")); if(!e)return false; e.click(); return true})()")
print('detail',click('查看详情')); time.sleep(1.2)
print('report',click('班级周报')); time.sleep(1.2)
print('ai report',click('生成 AI 分析')); time.sleep(26)
print('ai report text', 'AI 周报分析' in cdp.eval("document.body.innerText"), '模型生成' in cdp.eval("document.body.innerText"))
cdp.eval("document.querySelector('.report__lesson, .report__ai--lesson')?.scrollIntoView({block:'center'})")
time.sleep(0.6)
print('lesson',click('生成 AI 备课单')); time.sleep(30)
print('lesson text', 'AI 备课单' in cdp.eval("document.body.innerText"), '模型生成' in cdp.eval("document.body.innerText"))
shot=cdp.call('Page.captureScreenshot',{'format':'png'}); Path('qa-frontend-v2/teacher-ai-lesson.png').write_bytes(base64.b64decode(shot['data']))
print('heat tab',click('认知热力')); time.sleep(1.2)
print('rows',cdp.eval("document.querySelectorAll('.classes__heat-row').length"))
print('row click',cdp.eval("(()=>{const e=document.querySelector('.classes__heat-row'); if(!e)return false; e.click(); return true})()")); time.sleep(0.8)
print('intervention',click('生成 AI 干预建议')); time.sleep(30)
print('intervention text', 'AI 卡点干预' in cdp.eval("document.body.innerText"))
shot=cdp.call('Page.captureScreenshot',{'format':'png'}); Path('qa-frontend-v2/teacher-ai-intervention.png').write_bytes(base64.b64decode(shot['data']))
print('saved')
