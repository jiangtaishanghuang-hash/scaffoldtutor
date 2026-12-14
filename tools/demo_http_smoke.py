from __future__ import annotations
import json, urllib.request, urllib.error, http.cookiejar

BASE='http://127.0.0.1:8080'
PASSWORD='ChangeMe!2026'

class Client:
    def __init__(self):
        self.jar=http.cookiejar.CookieJar()
        self.opener=urllib.request.build_opener(urllib.request.HTTPCookieProcessor(self.jar))
    def call(self, method, path, body=None):
        data=json.dumps(body,ensure_ascii=False).encode() if body is not None else None
        req=urllib.request.Request(BASE+path,data=data,method=method,headers={'Content-Type':'application/json'})
        try:
            with self.opener.open(req,timeout=60) as r:
                raw=r.read().decode(); return r.status, json.loads(raw) if raw else {}
        except urllib.error.HTTPError as e:
            raw=e.read().decode()
            try: payload=json.loads(raw)
            except Exception: payload=raw
            return e.code,payload

def login(c,user):
    s,b=c.call('POST','/api/auth/login',{'username':user,'password':PASSWORD})
    print(f'login {user}: {s} {b.get("user",{}).get("display_name") if isinstance(b,dict) else ""}')
    return s==200

student=Client(); teacher=Client()
assert login(student,'student1'); assert login(teacher,'teacher1')

print('\n[student] create turn')
s,b=student.call('POST','/api/turns',{'student_id':'usr-s11','topic':'演示数据连通性检查','require_plan_approval':False})
print('POST /turns',s,b if s>=400 else b.get('turn_id'))
if s!=201: raise SystemExit('create failed')
tid=b['turn_id']

print('\n[student] generate plan with materials')
mats=[{'node_ref':'kp-2.1','title':'二次函数图像与顶点'},{'node_ref':'kp-2.2','title':'开口方向与顶点'}]
s,b=student.call('POST',f'/api/turns/{tid}/plan/generate',{'goal':'掌握二次函数图像与顶点','materials':mats})
print('POST /plan/generate',s, 'plan_source=',b.get('plan_source') if isinstance(b,dict) else None)
if s!=201: raise SystemExit('generate failed')

print('\n[student] read steps')
s,b=student.call('GET',f'/api/turns/{tid}')
steps=b.get('steps',[]) if isinstance(b,dict) else []
print('GET /turns/{id}',s,'status=',b.get('turn',{}).get('status') if isinstance(b,dict) else None,'steps=',[(x.get('order_no'),x.get('node_title')) for x in steps])

if steps:
    print('\n[student] start step 1')
    s,b=student.call('POST',f'/api/turns/{tid}/steps/1/start')
    print('POST /steps/1/start',s, b if s>=400 else b)
    print('\n[student] complete step 1 without mastery (expect 409)')
    s,b=student.call('POST',f'/api/turns/{tid}/steps/1/complete')
    print('POST /steps/1/complete',s, b if s>=400 else b)

print('\n[student] AI chat')
s,b=student.call('POST',f'/api/turns/{tid}/assistant/chat',{'question':'为什么要先看顶点？'})
print('POST /assistant/chat',s, 'node=',b.get('node_ref') if isinstance(b,dict) else None, 'len=',len(b.get('answer','')) if isinstance(b,dict) else None)

print('\n[teacher] AI report')
s,b=teacher.call('GET','/api/classes/cls-c1/report/ai?days=7')
print('GET /report/ai',s,'source=',b.get('source') if isinstance(b,dict) else None,'summary_len=',len(b.get('summary','')) if isinstance(b,dict) else None)
print('\n[teacher] intervention')
s,b=teacher.call('GET','/api/classes/cls-c1/intervention/kp-2.1')
print('GET /intervention',s,'source=',b.get('source') if isinstance(b,dict) else None,'summary_len=',len(b.get('summary','')) if isinstance(b,dict) else None)
print('\n[teacher] lesson draft')
s,b=teacher.call('GET','/api/classes/cls-c1/lesson-draft?topic='+urllib.parse.quote('二次函数图像'))
print('GET /lesson-draft',s,'source=',b.get('source') if isinstance(b,dict) else None,'objectives=',len(b.get('objectives',[])) if isinstance(b,dict) else None)
