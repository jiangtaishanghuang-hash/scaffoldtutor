import fs from 'node:fs'
const PORT = 9333, BASE = `http://127.0.0.1:${PORT}`
const sleep = (ms) => new Promise((r) => setTimeout(r, ms))
const env = fs.readFileSync('deploy/.env', 'utf8')
const pw = (env.match(/^AUTH_SEED_PASSWORD=(.*)$/m) || [])[1]?.trim().replace(/^["']|["']$/g, '')
const created = await (await fetch(`${BASE}/json/new?url=about:blank`, { method: 'PUT' })).json()
const ws = new WebSocket(created.webSocketDebuggerUrl)
let seq = 0
const pending = new Map(), api = [], toasts = [], errors = []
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
await send('Page.navigate', { url: 'http://127.0.0.1:8080/#/login' }); await sleep(1800)
console.log('login', await ev(`fetch('/api/auth/login',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({username:'student1',password:${JSON.stringify(pw)}})}).then(r=>r.status)`))
await send('Page.navigate', { url: 'http://127.0.0.1:8080/#/stream/1abe1863-ffa8-4240-a351-3c2dbdd3663d' }); await sleep(3000)
console.log('has box', await ev('!!document.querySelector(".step-board__generate")'))
console.log('fill', await ev(`(()=>{const a=document.querySelector('.step-board__generate textarea');if(!a)return 'no-area';const s=Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype,'value').set;s.call(a,'掌握二次函数的图像与性质');a.dispatchEvent(new Event('input',{bubbles:true}));return 'filled'})()`))
await sleep(300)
console.log('click', await ev(`(()=>{const b=document.querySelector('.step-board__generate .st-btn');if(!b)return 'no-btn';if(b.disabled)return 'disabled';b.click();return 'clicked'})()`))
await sleep(10000)
console.log('notice', await ev(`document.querySelector('.step-board__generate-notice')?.textContent?.trim() ?? ''`))
console.log('toast', await ev(`[...document.querySelectorAll('.van-toast,.van-notify,.st-toast')].map(e=>e.textContent.trim()).filter(Boolean).slice(-5)`))
console.log('body', (await ev('document.body.innerText')).slice(0, 1000).replace(/\n+/g, ' | '))
console.log('api', JSON.stringify(api.slice(-10)))
console.log('errors', errors.slice(-5))
const d = await send('Page.captureScreenshot', { format: 'png' }); fs.writeFileSync('qa-frontend-v2/student-stream-generate.png', Buffer.from(d.data, 'base64'))
ws.close(); process.exit(0)
