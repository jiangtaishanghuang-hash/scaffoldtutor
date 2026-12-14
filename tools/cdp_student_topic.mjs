import fs from 'node:fs'
const PORT = 9333, BASE = `http://127.0.0.1:${PORT}`
const sleep = (ms) => new Promise((r) => setTimeout(r, ms))
const env = fs.readFileSync('deploy/.env', 'utf8')
const pw = (env.match(/^AUTH_SEED_PASSWORD=(.*)$/m) || [])[1]?.trim().replace(/^["']|["']$/g, '')
const created = await (await fetch(`${BASE}/json/new?url=about:blank`, { method: 'PUT' })).json()
const ws = new WebSocket(created.webSocketDebuggerUrl)
let seq = 0
const pending = new Map(), api = [], errors = []
ws.addEventListener('message', (e) => {
  const m = JSON.parse(e.data)
  if (m.id && pending.has(m.id)) { const p = pending.get(m.id); pending.delete(m.id); m.error ? p.reject(new Error(JSON.stringify(m.error))) : p.resolve(m.result) }
  if (m.method === 'Network.responseReceived' && m.params.response.url.includes('/api/')) api.push({ status: m.params.response.status, url: m.params.response.url.replace('http://127.0.0.1:8080', '') })
  if (m.method === 'Runtime.exceptionThrown') errors.push(m.params.exceptionDetails.exception?.description || m.params.exceptionDetails.text)
})
await new Promise((r) => ws.addEventListener('open', r, { once: true }))
const send = (method, params = {}) => new Promise((resolve, reject) => { const id = ++seq; pending.set(id, { resolve, reject }); ws.send(JSON.stringify({ id, method, params })) })
const ev = async (expr) => { const r = await send('Runtime.evaluate', { expression: expr, awaitPromise: true, returnByValue: true }); if (r.exceptionDetails) throw new Error(r.exceptionDetails.exception?.description); return r.result?.value }
await send('Page.enable'); await send('Runtime.enable'); await send('Network.enable')
await send('Emulation.setDeviceMetricsOverride', { width: 1440, height: 900, deviceScaleFactor: 1, mobile: false })
await send('Page.navigate', { url: 'http://127.0.0.1:8080/#/login' }); await sleep(2000)
console.log('login', await ev(`fetch('/api/auth/login',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({username:'student1',password:${JSON.stringify(pw)}})}).then(r=>r.status)`))
await send('Page.navigate', { url: 'http://127.0.0.1:8080/#/task-board' }); await sleep(2500)
const click = async (text) => ev(`(()=>{const b=[...document.querySelectorAll('button')].find(e=>e.textContent.includes(${JSON.stringify(text)}));if(!b)return 'no:${text}';if(b.disabled)return 'disabled:${text}';b.click();return 'ok:${text}'})()`)
console.log('open', await click('生成今日计划')); await sleep(400)
console.log('tab', await ev(`(()=>{const t=[...document.querySelectorAll('.taskboard-tabs .st-tab')].find(e=>e.textContent.includes('直接输入主题'));if(!t)return 'no-tab';t.click();return 'tab'})()`)); await sleep(300)
console.log('fill', await ev(`(()=>{const a=document.querySelector('.taskboard-form .st-input');if(!a)return 'no-input';const s=Object.getOwnPropertyDescriptor(HTMLInputElement.prototype,'value').set;s.call(a,'二次函数');a.dispatchEvent(new Event('input',{bubbles:true}));return 'filled'})()`)); await sleep(300)
await ev('document.querySelector(".taskboard-form .st-btn")?.scrollIntoView({block:"center"})'); await sleep(300)
console.log('submit', await click('开始学习')); await sleep(6000)
console.log('hash', await ev('location.hash'))
console.log('body', (await ev('document.body.innerText')).slice(0, 1200).replace(/\n+/g, ' | '))
console.log('api', JSON.stringify(api.slice(-10)))
console.log('errors', errors.slice(-5))
const d = await send('Page.captureScreenshot', { format: 'png' }); fs.writeFileSync('qa-frontend-v2/student-topic-only.png', Buffer.from(d.data, 'base64'))
ws.close(); process.exit(0)
