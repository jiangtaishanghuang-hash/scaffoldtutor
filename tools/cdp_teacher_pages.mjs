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
  if (m.id && pending.has(m.id)) {
    const p = pending.get(m.id); pending.delete(m.id)
    m.error ? p.reject(new Error(JSON.stringify(m.error))) : p.resolve(m.result)
  }
  if (m.method === 'Network.responseReceived' && m.params.response.url.includes('/api/')) {
    const s = m.params.response.status
    if (s >= 400) api.push({ status: s, url: m.params.response.url.replace('http://127.0.0.1:8080', '') })
  }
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
await send('Page.enable'); await send('Runtime.enable'); await send('Network.enable')
await send('Emulation.setDeviceMetricsOverride', { width: 1440, height: 900, deviceScaleFactor: 1, mobile: false })
await send('Page.navigate', { url: 'http://127.0.0.1:8080/#/login' }); await sleep(2200)
await ev(`fetch('/api/auth/login',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({username:'teacher1',password:${JSON.stringify(pw)}})})`)
for (const [name, hash] of [['classes', '#/teacher/classes'], ['evaluations', '#/teacher/evaluations'], ['workbench', '#/teacher/workbench']]) {
  await send('Page.navigate', { url: `http://127.0.0.1:8080/${hash}` }); await sleep(3000)
  console.log(`\n## ${name} ${hash}`)
  console.log((await ev('document.body.innerText')).slice(0, 900).replace(/\n+/g, ' | '))
  console.log('toast', await ev(`[...document.querySelectorAll('.van-toast,.van-notify,.st-toast')].map(e=>e.textContent.trim())`))
}
console.log('\napi>=400', JSON.stringify(api))
console.log('errors', errors.slice(-5))
ws.close(); process.exit(0)
