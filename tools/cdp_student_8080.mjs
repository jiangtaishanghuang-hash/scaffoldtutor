import fs from 'node:fs'
const PORT = 9333, BASE = `http://127.0.0.1:${PORT}`
const sleep = (ms) => new Promise((r) => setTimeout(r, ms))
const env = fs.readFileSync('deploy/.env', 'utf8')
const pw = (env.match(/^AUTH_SEED_PASSWORD=(.*)$/m) || [])[1]?.trim().replace(/^["']|["']$/g, '')
const created = await (await fetch(`${BASE}/json/new?url=about:blank`, { method: 'PUT' })).json()
const ws = new WebSocket(created.webSocketDebuggerUrl)
let seq = 0
const pending = new Map()
const logs = []
const errors = []
const api = []
ws.addEventListener('message', (e) => {
  const m = JSON.parse(e.data)
  if (m.id && pending.has(m.id)) {
    const p = pending.get(m.id)
    pending.delete(m.id)
    m.error ? p.reject(new Error(JSON.stringify(m.error))) : p.resolve(m.result)
  }
  if (m.method === 'Network.responseReceived' && m.params.response.url.includes('/api/')) {
    api.push({ status: m.params.response.status, url: m.params.response.url.replace('http://127.0.0.1:8080', '') })
  }
  if (m.method === 'Runtime.consoleAPICalled') logs.push(m.params.args.map((a) => a.value ?? a.description ?? '').join(' '))
  if (m.method === 'Runtime.exceptionThrown') errors.push(m.params.exceptionDetails.exception?.description || m.params.exceptionDetails.text)
})
await new Promise((r) => ws.addEventListener('open', r, { once: true }))
const send = (method, params = {}) => new Promise((resolve, reject) => {
  const id = ++seq
  pending.set(id, { resolve, reject })
  ws.send(JSON.stringify({ id, method, params }))
})
const ev = async (expr) => {
  const r = await send('Runtime.evaluate', { expression: expr, awaitPromise: true, returnByValue: true })
  if (r.exceptionDetails) throw new Error(r.exceptionDetails.exception?.description)
  return r.result?.value
}
const shot = async (name) => {
  const d = await send('Page.captureScreenshot', { format: 'png' })
  fs.writeFileSync(`qa-frontend-v2/${name}.png`, Buffer.from(d.data, 'base64'))
}
await send('Page.enable')
await send('Runtime.enable')
await send('Network.enable')
await send('Emulation.setDeviceMetricsOverride', { width: 1440, height: 900, deviceScaleFactor: 1, mobile: false })
await send('Page.navigate', { url: 'http://127.0.0.1:8080/#/login' })
await sleep(2500)
console.log('login page hash', await ev('location.hash'))
const login = await ev(`fetch('/api/auth/login',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({username:'student1',password:${JSON.stringify(pw)}})}).then(async r=>({status:r.status,body:(await r.text()).slice(0,300)}))`)
console.log('login', JSON.stringify(login))
await send('Page.navigate', { url: 'http://127.0.0.1:8080/#/task-board' })
await sleep(3000)
console.log('task hash', await ev('location.hash'))
console.log('body', (await ev('document.body.innerText')).slice(0, 900).replace(/\n+/g, ' | '))
console.log('tabs', await ev(`[...document.querySelectorAll('.taskboard-tabs .st-tab')].map(e=>e.textContent.trim())`))
console.log('buttons', await ev(`[...document.querySelectorAll('button')].map(e=>e.textContent.trim()).filter(Boolean).slice(0,20)`))
console.log('textareas', await ev(`document.querySelectorAll('textarea').length`))
const typed = await ev(`(()=>{const tabs=[...document.querySelectorAll('.taskboard-tabs .st-tab')];const t=tabs.find(e=>e.textContent.includes('课程资料'));if(!t)return 'no-tab';t.click();return 'tab'})()`)
await sleep(400)
const filled = await ev(`(()=>{const a=document.querySelector('.taskboard-form textarea');if(!a)return 'no-area';const s=Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype,'value').set;s.call(a,'kp-2.1 | 二次函数的一般式与图像\\nkp-2.2 | 顶点式与对称轴\\nkp-2.3 | 开口方向与最值');a.dispatchEvent(new Event('input',{bubbles:true}));return 'filled'})()`)
await sleep(400)
console.log('typed', typed, 'filled', filled, 'count', await ev(`document.querySelector('.taskboard-count')?.textContent?.trim()??''`))
await shot('student-before-generate')
const clicked = await ev(`(()=>{const b=[...document.querySelectorAll('.taskboard-form .st-btn')].find(e=>e.textContent.includes('生成计划'));if(!b)return 'no-btn';if(b.disabled)return 'disabled';b.click();return 'clicked'})()`)
console.log('clicked', clicked)
await sleep(7000)
console.log('after hash', await ev('location.hash'))
console.log('toasts', await ev(`[...document.querySelectorAll('.van-toast,.van-notify,.st-toast')].map(e=>e.textContent.trim())`))
console.log('body after', (await ev('document.body.innerText')).slice(0, 1200).replace(/\n+/g, ' | '))
console.log('api', JSON.stringify(api.slice(-12)))
console.log('console', logs.slice(-10))
console.log('errors', errors.slice(-5))
await shot('student-after-generate')
ws.close()
process.exit(0)
