from __future__ import annotations
import base64, json, time, urllib.request
from pathlib import Path
from cdp_tutor_shot import CDP, read_env_password

PORT=9335
created=json.loads(urllib.request.urlopen(urllib.request.Request(f'http://127.0.0.1:{PORT}/json/new?url=about:blank',method='PUT')).read())
cdp=CDP(created['webSocketDebuggerUrl'])
for m in ('Page.enable','Runtime.enable','Network.enable'): cdp.call(m)
cdp.call('Emulation.setDeviceMetricsOverride',{'width':1440,'height':900,'deviceScaleFactor':1,'mobile':False})
cdp.call('Page.navigate',{'url':'http://127.0.0.1:8080/#/login'}); time.sleep(1.6)
pw=read_env_password()
print('login', cdp.eval("fetch('/api/auth/login',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({username:'student1',password:"+json.dumps(pw)+"})}).then(r=>r.status)"))
cdp.call('Page.navigate',{'url':'http://127.0.0.1:8080/#/profile'}); time.sleep(2.5)
text='我看例题能看懂，但自己一动笔就卡；做题容易走神，最好 15 分钟一段；卡住时希望先给一点提示，做完马上知道对不对，不要直接给答案。'
js='''(()=>{const ta=[...document.querySelectorAll('textarea')].find(x=>(x.placeholder||'').includes('例题'));if(!ta)return 'no textarea';const set=Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype,'value').set;set.call(ta, %s);ta.dispatchEvent(new Event('input',{bubbles:true}));const btn=[...document.querySelectorAll('button')].find(x=>(x.textContent||'').includes('识别学习习惯'));if(!btn)return 'no button';btn.click();return 'clicked';})()''' % json.dumps(text)
print('action', cdp.eval(js))
time.sleep(3)
print('has', cdp.eval("document.body.innerText.includes('识别结果')"), cdp.eval("document.body.innerText.includes('学习节奏')"), cdp.eval("document.body.innerText.includes('例子先行')"))
print('head', cdp.eval('document.body.innerText').replace('\n',' | ')[:500])
cdp.eval("window.scrollTo(0, document.body.scrollHeight*0.45)")
time.sleep(0.5)
shot=cdp.call('Page.captureScreenshot',{'format':'png'})
Path('qa-frontend-v2/student-habits.png').write_bytes(base64.b64decode(shot['data']))
print('saved')
