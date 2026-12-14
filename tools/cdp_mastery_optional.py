from __future__ import annotations
import base64,json,time,urllib.request
from pathlib import Path
from cdp_tutor_shot import CDP, read_env_password

PORT=9334
created=json.loads(urllib.request.urlopen(urllib.request.Request(f'http://127.0.0.1:{PORT}/json/new?url=about:blank',method='PUT')).read())
cdp=CDP(created['webSocketDebuggerUrl'])
for m in ('Page.enable','Runtime.enable','Network.enable'): cdp.call(m)
cdp.call('Emulation.setDeviceMetricsOverride',{'width':1440,'height':900,'deviceScaleFactor':1,'mobile':False})
cdp.call('Page.navigate',{'url':'http://127.0.0.1:8080/#/login'}); time.sleep(1.5)
pw=read_env_password(); print('login', cdp.eval("fetch('/api/auth/login',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({username:'student1',password:"+json.dumps(pw)+"})}).then(r=>r.status)"))
turn=cdp.eval("""(async()=>{const r=await fetch('/api/turns',{method:'POST',headers:{'Content-Type':'application/json','Idempotency-Key':crypto.randomUUID()},body:JSON.stringify({student_id:'usr-s11',topic:'未配置过关知识点验证'})});return {status:r.status,body:await r.json()};})()""")
print('turn', turn['status'], turn['body'].get('turn_id'))
tid=turn['body']['turn_id']
gen=cdp.eval("""(async(tid)=>{const r=await fetch('/api/turns/'+encodeURIComponent(tid)+'/plan/generate',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({goal:'掌握二次函数图像与顶点',materials:[{node_ref:'kp-2.1',title:'二次函数图像与顶点'},{node_ref:'kp-2.2',title:'顶点与对称轴'}]})});return {status:r.status,body:await r.json()};})("""+json.dumps(tid)+")")
print('generate',gen['status'], json.dumps(gen['body'],ensure_ascii=False)[:300])
for _ in range(10):
    st=cdp.eval("""(async(tid)=>{const r=await fetch('/api/turns/'+encodeURIComponent(tid));return await r.json()})("""+json.dumps(tid)+")")
    if st.get('status') in ('READY','PENDING_GATE'): break
    time.sleep(0.8)
print('turn status',st.get('status'))
start=cdp.eval("""(async(tid)=>{const r=await fetch('/api/turns/'+encodeURIComponent(tid)+'/steps/1/start',{method:'POST',headers:{'Content-Type':'application/json'},body:'{}'});return {status:r.status,body:await r.json()}})("""+json.dumps(tid)+")")
print('start',start['status'],json.dumps(start['body'],ensure_ascii=False)[:200])
cdp.eval("localStorage.setItem('scaffoldtutor.recentTurns.v1',"+json.dumps(json.dumps([{'turnId':tid,'topic':'未配置过关知识点验证','createdAt':'2026-12-13T15:30:00.000Z','learningMode':'class'}],ensure_ascii=False))+")")
cdp.call('Page.navigate',{'url':f'http://127.0.0.1:8080/#/replay?turn={tid}'}); time.sleep(3)
print('has', cdp.eval("document.body.innerText.includes('当前知识点')"), cdp.eval("document.body.innerText.includes('无需过关')"))
print('body', cdp.eval('document.body.innerText').replace('\n',' | ')[:700])
# scroll mastery into view
cdp.eval("document.querySelector('.kp-mastery')?.scrollIntoView({block:'center'})"); time.sleep(0.5)
shot=cdp.call('Page.captureScreenshot',{'format':'png'})
Path('qa-frontend-v2/student-mastery-optional.png').write_bytes(base64.b64decode(shot['data']))
print('saved')
