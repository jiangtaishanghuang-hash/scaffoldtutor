import base64, json, time, urllib.request
from pathlib import Path

def http(url):
    with urllib.request.urlopen(url, timeout=10) as r:
        return json.load(r)

tabs = http('http://127.0.0.1:9333/json')
page = next(t for t in tabs if t.get('type') == 'page')
import websocket
ws = websocket.create_connection(page['webSocketDebuggerUrl'], timeout=30)
mid = 0
def call(method, params=None):
    global mid
    mid += 1
    ws.send(json.dumps({'id': mid, 'method': method, 'params': params or {}}))
    while True:
        msg = json.loads(ws.recv())
        if msg.get('id') == mid:
            return msg.get('result', {})
def js(expr):
    return call('Runtime.evaluate', {'expression': expr, 'returnByValue': True, 'awaitPromise': True}).get('result', {}).get('value')

call('Page.enable')
call('Page.navigate', {'url': 'http://127.0.0.1:8081/login'})
time.sleep(3)
print('url', js('location.href'))
print('portal', js("document.querySelector('.login-portal')?.innerText ?? ''"))
print('hint', js("document.querySelector('.login-hint')?.innerText ?? ''"))
shot = call('Page.captureScreenshot', {'format': 'png'})
Path('qa-frontend-v2/login-8081.png').write_bytes(base64.b64decode(shot['data']))
print('saved qa-frontend-v2/login-8081.png')
ws.close()
