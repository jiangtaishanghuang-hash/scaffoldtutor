import fs from 'node:fs'
const PORT = 9333, BASE = `http://127.0.0.1:${PORT}`
const sleep = (ms) => new Promise((r) => setTimeout(r, ms))
const env = fs.readFileSync('deploy/.env', 'utf8')
const pw = (env.match(/^AUTH_SEED_PASSWORD=(.*)$/m) || [])[1]?.trim().replace(/^["']|["']$/g, '')
const created = await (await fetch(`${BASE}/json/new?url=about:blank`, { method: 'PUT' })).json()
const ws = new WebSocket(created.webSocketDebuggerUrl)
let seq = 0
const pending = new Map()
const logs = [], errors = [], api = []
ws.addEventListener('message', (e) => {
  const m = JSON.parse(e.data)
  if (m.id && pending.has(m.id)) {
    const p = pending.get(m.id); pending.delete(m.id)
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
  const id = ++seq; pending.set(id, { resolve, reject }); ws.send(JSON.stringify({ id, method, params }))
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
await send('Page.enable'); await send('Runtime.enable'); await send('Network.enable')
await send('Emulation.setDeviceMetricsOverride', { width: 1440, height: 900, deviceScaleFactor: 1, mobile: false })
await send('Page.navigate', { url: 'http://127.0.0.1:8080/#/login' }); await sleep(2500)
const login = await ev(`fetch('/api/auth/login',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({username:'teacher1',password:${JSON.stringify(pw)}})}).then(async r=>({status:r.status,body:(await r.text()).slice(0,200)}))`)
console.log('login', JSON.stringify(login))
await send('Page.navigate', { url: 'http://127.0.0.1:8080/#/teacher/plans' }); await sleep(3500)
console.log('hash', await ev('location.hash'))
console.log('body', (await ev('document.body.innerText')).slice(0, 1200).replace(/\n+/g, ' | '))
console.log('buttons', await ev(`[...document.querySelectorAll('button')].map(e=>e.textContent.trim()).filter(Boolean).slice(0,30)`))
console.log('reject', await ev(`[...document.querySelectorAll('button')].filter(e=>e.textContent.includes('驳回')).length`))
console.log('api', JSON.stringify(api.slice(-20)))
console.log('console', logs.slice(-8)); console.log('errors', errors.slice(-5))
await shot('teacher-plans-8080')
ws.close(); process.exit(0)
