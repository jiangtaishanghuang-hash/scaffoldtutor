import fs from 'node:fs'
const PORT = 9333, BASE = `http://127.0.0.1:${PORT}`
const sleep = (ms) => new Promise((r) => setTimeout(r, ms))
const env = fs.readFileSync('deploy/.env', 'utf8')
const pw = (env.match(/^AUTH_SEED_PASSWORD=(.*)$/m) || [])[1]?.trim().replace(/^["']|["']$/g, '')
const created = await (await fetch(`${BASE}/json/new?url=about:blank`, { method: 'PUT' })).json()
const ws = new WebSocket(created.webSocketDebuggerUrl)
let seq = 0
const pending = new Map()
ws.addEventListener('message', (e) => {
  const m = JSON.parse(e.data)
  if (m.id && pending.has(m.id)) {
    const p = pending.get(m.id); pending.delete(m.id)
    m.error ? p.reject(new Error(JSON.stringify(m.error))) : p.resolve(m.result)
  }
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
await send('Page.enable'); await send('Runtime.enable')
await send('Emulation.setDeviceMetricsOverride', { width: 1440, height: 900, deviceScaleFactor: 1, mobile: false })
await send('Page.navigate', { url: 'http://127.0.0.1:8080/#/login' }); await sleep(1500)
await ev(`fetch('/api/auth/login',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({username:'teacher1',password:${JSON.stringify(pw)}})})`)
await send('Page.navigate', { url: 'http://127.0.0.1:8080/#/teacher/plans?tab=approved' }); await sleep(2200)
await ev(`(()=>{const b=[...document.querySelectorAll('button')].find(x=>x.textContent.trim()==='查看'); b&&b.click()})()`)
await sleep(1500)
const clicked = await ev(`(()=>{const b=[...document.querySelectorAll('button,.van-tab')].find(x=>x.textContent.trim()==='路径调整'); if(!b) return false; b.click(); return true})()`)
await sleep(2200)
console.log('pathTab', clicked)
console.log((await ev('document.body.innerText')).slice(-1300).replace(/\n+/g, ' | '))
const shot = await send('Page.captureScreenshot', { format: 'png', captureBeyondViewport: false })
fs.writeFileSync('qa-frontend-v2/teacher-path-fixed.png', Buffer.from(shot.data, 'base64'))
console.log('screenshot qa-frontend-v2/teacher-path-fixed.png')
ws.close()
