import fs from 'node:fs'

const PORT = 9333
const BASE = `http://127.0.0.1:${PORT}`
const TURN = '6ed9fbfb-585b-49fc-b3d1-dfb7415129ef'
const sleep = (ms) => new Promise((r) => setTimeout(r, ms))
const env = fs.readFileSync('deploy/.env', 'utf8')
const pw = (env.match(/^AUTH_SEED_PASSWORD=(.*)$/m) || [])[1]?.trim().replace(/^["']|["']$/g, '')

const created = await (await fetch(`${BASE}/json/new?url=about:blank`, { method: 'PUT' })).json()
const ws = new WebSocket(created.webSocketDebuggerUrl)
let seq = 0
const pending = new Map()
const api = []
const errors = []
ws.addEventListener('message', (e) => {
  const m = JSON.parse(e.data)
  if (m.id && pending.has(m.id)) {
    const p = pending.get(m.id)
    pending.delete(m.id)
    m.error ? p.reject(new Error(JSON.stringify(m.error))) : p.resolve(m.result)
  }
  if (m.method === 'Network.responseReceived' && m.params.response.url.includes('/api/')) {
    api.push({
      status: m.params.response.status,
      url: m.params.response.url.replace('http://127.0.0.1:8080', '')
    })
  }
  if (m.method === 'Runtime.exceptionThrown') {
    errors.push(m.params.exceptionDetails.exception?.description || m.params.exceptionDetails.text)
  }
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
await send('Emulation.setDeviceMetricsOverride', {
  width: 1440, height: 900, deviceScaleFactor: 1, mobile: false
})
await send('Page.navigate', { url: 'http://127.0.0.1:8080/#/login' })
await sleep(2200)
const login = await ev(
  `fetch('/api/auth/login',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({username:'student1',password:${JSON.stringify(pw)}})}).then(r=>r.status)`
)
console.log('login', login)
await send('Page.navigate', { url: `http://127.0.0.1:8080/#/stream/${TURN}` })
await sleep(3500)
console.log('hash', await ev('location.hash'))
console.log('tabs', await ev(`[...document.querySelectorAll('.stream-tabs .st-tab')].map(e=>e.textContent.trim())`))
const tab = await ev(`(()=>{const t=[...document.querySelectorAll('.stream-tabs .st-tab')].find(e=>e.textContent.includes('AI 助手'));if(!t)return 'no-tab';t.click();return 'clicked'})()`)
console.log('tab', tab)
await sleep(700)
console.log('panel', (await ev('document.body.innerText')).slice(-700).replace(/\\n+/g, ' | '))
const chip = await ev(`(()=>{const b=[...document.querySelectorAll('.tutor__chip')].find(e=>e.textContent.includes('先解释'));if(!b)return 'no-chip';b.click();return b.textContent.trim()})()`)
console.log('chip', chip)
await sleep(9000)
console.log('bubbles', await ev(`[...document.querySelectorAll('.tutor__bubble')].map(e=>e.innerText.trim()).slice(-4)`))
console.log('error', await ev(`document.querySelector('.tutor__error')?.innerText ?? ''`))
console.log('api', JSON.stringify(api.slice(-8)))
console.log('errors', errors.slice(-3))
await shot('student-tutor-chat')
ws.close()
process.exit(0)
