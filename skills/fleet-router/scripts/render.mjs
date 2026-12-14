// 把 HTML 里每个选中元素截成 PNG（用已启动的 Edge CDP :9335）
// node render.mjs --html build/deck/scenes.html --out build/scenes --selector .shot
// node render.mjs --html build/deck/figures.html --out build/figures --selector .shot --transparent
import { mkdirSync, writeFileSync } from 'node:fs'
import { resolve } from 'node:path'
import { pathToFileURL } from 'node:url'

const argv = process.argv.slice(2)
const opt = (k, d) => (argv.includes(k) ? argv[argv.indexOf(k) + 1] : d)
const htmlPath = resolve(opt('--html', 'build/deck/index.html'))
const outDir = resolve(opt('--out', 'build/frames'))
const sel = opt('--selector', '.card')
const scale = Number(opt('--scale', '1'))
const port = Number(opt('--port', '9335'))
const transparent = argv.includes('--transparent')
mkdirSync(outDir, { recursive: true })

const list = await (await fetch(`http://127.0.0.1:${port}/json/list`)).json()
const target = list.find((t) => t.type === 'page')
if (!target) throw new Error('没有可用的 page target')
const ws = new WebSocket(target.webSocketDebuggerUrl)
await new Promise((res, rej) => { ws.onopen = res; ws.onerror = rej })

let id = 0
const pending = new Map()
ws.onmessage = (ev) => {
  const m = JSON.parse(ev.data)
  if (m.id && pending.has(m.id)) {
    const { res, rej } = pending.get(m.id)
    pending.delete(m.id)
    m.error ? rej(new Error(JSON.stringify(m.error))) : res(m.result)
  }
}
const send = (method, params = {}) => new Promise((res, rej) => {
  const mid = ++id
  pending.set(mid, { res, rej })
  ws.send(JSON.stringify({ id: mid, method, params }))
})

await send('Page.enable')
await send('Runtime.enable')
await send('Emulation.setDeviceMetricsOverride', { width: 1400, height: 2000, deviceScaleFactor: 1, mobile: false })
if (transparent) await send('Emulation.setDefaultBackgroundColorOverride', { color: { r: 0, g: 0, b: 0, a: 0 } })
await send('Page.navigate', { url: pathToFileURL(htmlPath).href })
await new Promise((r) => setTimeout(r, 1500))
await send('Runtime.evaluate', { expression: 'document.fonts.ready.then(()=>1)', awaitPromise: true })
await send('Runtime.evaluate', {
  expression: 'Promise.all(Array.from(document.images).map(img => img.complete ? 1 : new Promise(r => { img.onload = r; img.onerror = r }))).then(()=>1)',
  awaitPromise: true,
})
await new Promise((r) => setTimeout(r, 400))

const { result } = await send('Runtime.evaluate', {
  expression: `Array.from(document.querySelectorAll(${JSON.stringify(sel)})).map(e=>{const r=e.getBoundingClientRect();return {id:e.id,x:r.left+window.scrollX,y:r.top+window.scrollY,w:r.width,h:r.height}})`,
  returnByValue: true,
})
for (const box of result.value) {
  const shot = await send('Page.captureScreenshot', {
    format: 'png',
    captureBeyondViewport: true,
    omitBackground: transparent,
    clip: { x: box.x, y: box.y, width: box.w, height: box.h, scale },
  })
  writeFileSync(resolve(outDir, box.id + '.png'), Buffer.from(shot.data, 'base64'))
  process.stdout.write('.')
}
console.log(`\nwrote ${result.value.length} frames -> ${outDir}`)
ws.close()