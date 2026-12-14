from __future__ import annotations
import base64, json, time, urllib.request
from pathlib import Path
from cdp_tutor_shot import CDP, read_env_password

PORT=9334
created=json.loads(urllib.request.urlopen(urllib.request.Request(f'http://127.0.0.1:{PORT}/json/new?url=about:blank',method='PUT')).read())
cdp=CDP(created['webSocketDebuggerUrl'])
for m in ('Page.enable','Runtime.enable','Network.enable'): cdp.call(m)
cdp.call('Emulation.setDeviceMetricsOverride',{'width':1440,'height':900,'deviceScaleFactor':1,'mobile':False})
cdp.call('Page.navigate',{'url':'http://127.0.0.1:8080/#/login'}); time.sleep(1.5)
pw=read_env_password()
print('login', cdp.eval("fetch('/api/auth/login',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({username:'student1',password:"+json.dumps(pw)+"})}).then(r=>r.status)"))
turn=cdp.eval("""(async()=>{
 const r=await fetch('/api/turns',{method:'POST',headers:{'Content-Type':'application/json','Idempotency-Key':crypto.randomUUID()},body:JSON.stringify({student_id:'usr-s11',topic:'审批等待界面验证',require_plan_approval:true})});
 return {status:r.status,body:await r.json()};
})()""")
print('turn', turn['status'], json.dumps(turn['body'],ensure_ascii=False))
tid=turn['body']['turn_id']
gen=cdp.eval("""(async(tid)=>{
 const r=await fetch('/api/turns/'+encodeURIComponent(tid)+'/plan/generate',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({goal:'掌握二次函数图像与顶点',materials:[{node_ref:'kp-2.1',title:'二次函数图像与顶点'}]})});
 return {status:r.status,body:await r.json()};
})("""+json.dumps(tid)+")")
print('generate', gen['status'], json.dumps(gen['body'],ensure_ascii=False)[:500])
entry=json.dumps([{'turnId':tid,'topic':'审批等待界面验证','createdAt':'2026-12-13T15:00:00.000Z','learningMode':'class'}],ensure_ascii=False)
cdp.eval(f"localStorage.setItem('scaffoldtutor.recentTurns.v1',{json.dumps(entry)})")
cdp.call('Page.navigate',{'url':f'http://127.0.0.1:8080/#/replay?turn={tid}'}); time.sleep(3)
print('status', cdp.eval("document.body.innerText.includes('等待教师放行')"), cdp.eval("document.body.innerText.includes('计划已生成，等待教师放行')"))
print('head', cdp.eval('document.body.innerText').replace('\n',' | ')[:600])
shot=cdp.call('Page.captureScreenshot',{'format':'png'})
Path('qa-frontend-v2/student-pending-gate.png').write_bytes(base64.b64decode(shot['data']))
print('saved')
