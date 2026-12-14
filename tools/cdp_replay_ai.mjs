import fs from 'node:fs'
const PORT = 9333, BASE = `http://127.0.0.1:${PORT}`
const sleep = (ms) => new Promise((r) => setTimeout(r, ms))
const env = fs.readFileSync('deploy/.env', 'utf8')
const pw = (env.match(/^AUTH_SEED_PASSWORD=(.*)$/m) || [])[1]?.trim().replace(/^["']|["']$/g, '')
const created = await (await fetch(`${BASE}/json/new?url=about:blank`, { method: 'PUT' })).json()
const ws = new WebSocket(created.webSocketDebuggerUrl)
let seq = 0
const pending = new Map(), errors = [], api = []
ws.addEventListener('message', (e) => {
  const m = JSON.parse(e.data)
  if (m.id && pending.has(m.id)) { const p = pending.get(m.id); pending.delete(m.id); m.error ? p.reject(new Error(JSON.stringify(m.error))) : p.resolve(m.result) }
  if (m.method === 'Network.responseReceived' && m.params.response.url.includes('/api/')) api.push({ status: m.params.response.status, url: m.params.response.url.replace('http://127.0.0.1:8080', '') })
  if (m.method === 'Runtime.exceptionThrown') errors.push(m.params.exceptionDetails.exception?.description || m.params.exceptionDetails.text)
})
await new Promise((r) => ws.addEventListener('open', r, { once: true }))
const send = (method, params = {}) => new Promise((resolve, reject) => { const id = ++seq; pending.set(id, { resolve, reject }); ws.send(JSON.stringify({ id, method, params })) })
const ev = async (expr) => { const r = await send('Runtime.evaluate', { expression: expr, awaitPromise: true, returnByValue: true }); if (r.exceptionDetails) throw new Error(r.exceptionDetails.exception?.description); return r.result?.value }
const shot = async (name) => { const d = await send('Page.captureScreenshot', { format: 'png' }); fs.writeFileSync(`qa-frontend-v2/${name}.png`, Buffer.from(d.data, 'base64')) }
await send('Page.enable'); await send('Runtime.enable'); await send('Network.enable')
await send('Emulation.setDeviceMetricsOverride', { width: 1440, height: 900, deviceScaleFactor: 1, mobile: false })
await send('Page.navigate', { url: 'http://127.0.0.1:8080/#/login' }); await sleep(1800)
const login = await ev(`fetch('/api/auth/login',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({username:'student1',password:${JSON.stringify(pw)}})}).then(async r=>({status:r.status,body:(await r.text()).slice(0,160)}))`)
console.log('login', JSON.stringify(login))
const turnId = 'fc1d91e6-1097-4d78-927c-fb25b50c4d0c'
const check = await ev(`fetch('/api/turns/${turnId}/steps').then(async r=>({status:r.status,body:(await r.text()).slice(0,200)}))`)
console.log('steps', JSON.stringify(check))
await ev(`localStorage.setItem('scaffoldtutor.recentTurns.v1', JSON.stringify([{turnId:'${turnId}',topic:'二次函数：图像与性质',createdAt:new Date().toISOString(),learningMode:'class'}]))`)
await send('Page.navigate', { url: 'http://127.0.0.1:8080/#/replay' }); await sleep(2600)
console.log('hash', await ev('location.hash'))
console.log('head', (await ev('document.body.innerText')).slice(0, 1200).replace(/\n+/g, ' | '))
console.log('has', await ev(`({planJourney:document.body.innerText.includes('计划路程'),chat:document.body.innerText.includes('AI 对话'),tutor:document.body.innerText.includes('AI 学习助手'),planTitle:document.body.innerText.includes('计划 · 二次函数：图像与性质')})`))
console.log('scroll', await ev(`(()=>{const t=document.querySelector('.tutor');if(!t)return 'no-tutor';t.scrollIntoView({block:'center'});return 'ok'})()`))
await sleep(700)
await shot('student-replay-ai')
console.log('api', JSON.stringify(api.filter(x=>x.url.includes('/api/')).slice(-10)))
console.log('errors', errors.slice(-4))
ws.close(); process.exit(0)
