// Independent browser diagnostic. No app, external requests, stored TLS keys or raw errors.
// node scripts/probe-reload-fetch.mjs [--narrow] [--chromium]
// Exit 1 on any page/window error or unhandled rejection, 2 on an incomplete probe.
import assert from 'node:assert/strict'
import { execFileSync } from 'node:child_process'
import { createServer } from 'node:https'
import { chromium, webkit } from 'playwright'

const engine = process.argv.includes('--chromium') ? 'chromium' : 'webkit'
const touch = process.argv.includes('--narrow')
const html = `<!doctype html><button>Post</button><script>
const note = tag => console.debug('probe:' + tag)
addEventListener('error', e => note(e instanceof ErrorEvent ? 'windowError' : 'resourceError'), true)
addEventListener('unhandledrejection', () => note('unhandledRejection'))
addEventListener('pagehide', () => note('pagehide'))
async function pending() {
  note('attempt')
  try {
    await (await fetch('/pending')).json()
    note('completed')
  } catch {
    note('caught')
  }
}
const gate = new BroadcastChannel('reload')
gate.onmessage = pending
document.querySelector('button').onclick = async () => {
  if (location.search === '?inflight') void pending()
  try {
    await (await fetch('/receipt', { method: 'POST' })).json()
  } catch {
    note('postFailure')
  }
}
note('installed')
</script>`

async function run(browser, pem, phase, route) {
  const stages = []
  const keys = (
    'installed pagehide serverPost postFailure receipt reload reloadRequest release commit ' +
    'attempt request serverGet completed caught cancelled failed consoleError pageerror pendingAccess ' +
    'windowError resourceError unhandledRejection probeFailure'
  ).split(' ')
  const counts = Object.fromEntries(keys.map((key) => [key, 0]))
  function mark(tag) {
    if (!Object.hasOwn(counts, tag)) return
    stages.push(tag)
    counts[tag]++
  }
  const enter = Promise.withResolvers()
  const read = Promise.withResolvers()
  const hit = Promise.withResolvers()
  const document = (res) =>
    res.writeHead(200, { 'Content-Type': 'text/html', 'Cache-Control': 'no-store' }).end(html)
  let documents = 0
  const server = createServer({ key: pem, cert: pem }, async (req, res) => {
    if (req.url === '/signal') return res.end('<!doctype html>')
    if (req.url === '/?' + phase && req.method === 'GET') {
      if (++documents === 2) {
        mark('reloadRequest')
        if (phase === 'during') return enter.resolve(res)
      }
      return document(res)
    }
    if (req.url === '/pending' && req.method === 'GET') {
      mark('serverGet')
      hit.resolve()
      if (phase === 'inflight') return // Keep it in flight until navigation cancels it.
    } else if (req.url === '/receipt' && req.method === 'POST') {
      if (phase === 'inflight') await hit.promise
      mark('serverPost')
    } else return res.writeHead(404).end()
    res.end('{"ok":true}')
  })
  const viewport = touch ? { width: 390, height: 844 } : { width: 1360, height: 840 }
  const context = await browser.newContext({
    viewport,
    hasTouch: touch,
    serviceWorkers: 'block',
    ignoreHTTPSErrors: true,
  })
  try {
    await new Promise((ok, fail) => server.once('error', fail).listen(0, '127.0.0.1', ok))
    const origin = 'https://127.0.0.1:' + server.address().port
    context.setDefaultTimeout(10000)
    if (route)
      await context.route('**/*', (r) =>
        new URL(r.request().url()).origin === origin ? r.continue() : r.abort(),
      )
    const signal = await context.newPage()
    await signal.goto(origin + '/signal')
    const page = await context.newPage()
    page.on('console', (msg) => {
      if (msg.text().startsWith('probe:')) {
        const event = msg.text().slice(6)
        mark(event)
        if (['caught', 'completed'].includes(event)) read.resolve()
      } else if (msg.type() === 'error') mark('consoleError')
    })
    page.on('pageerror', (e) => {
      mark('pageerror')
      if (e.message.includes('/pending due to access control checks')) mark('pendingAccess')
    })
    page.on('request', (q) => {
      if (q.url() === origin + '/pending') mark('request')
    })
    page.on('requestfailed', (q) =>
      mark(/abort|cancel/i.test(q.failure()?.errorText) ? 'cancelled' : 'failed'),
    )
    await page.goto(origin + '/?' + phase)
    const button = page.getByRole('button')
    const [ack] = await Promise.all([
      page.waitForResponse(origin + '/receipt'),
      touch ? button.tap() : button.click(),
    ])
    assert.ok(ack.ok() && (await ack.json()).ok)
    mark('receipt')
    if (phase === 'settled') await page.evaluate(() => pending())
    page.once('framenavigated', () => mark('commit'))
    mark('reload')
    const reload = page.reload()
    // Only the old document can receive this signal. The server has the
    // second document request but withholds the page until the fetch settles.
    const trigger = async () => {
      if (phase !== 'during') return
      const res = await enter.promise
      await signal.evaluate(() => new BroadcastChannel('reload').postMessage(true))
      await read.promise
      mark('release')
      document(res)
    }
    await Promise.all([reload, trigger()])
    await page.evaluate(() => new Promise(requestAnimationFrame))
    assert.equal(documents, 2)
    for (const tag of ['serverPost', 'attempt', 'reloadRequest', 'commit']) assert.equal(counts[tag], 1)
    assert.ok(counts.installed === 2 && !counts.postFailure)
    if (phase === 'during') {
      assert.ok(stages.indexOf('attempt') > stages.indexOf('reloadRequest'))
      assert.ok(
        stages.indexOf('release') < stages.indexOf('commit') && counts.completed + counts.caught === 1,
      )
    } else {
      assert.equal(counts.serverGet, 1)
      assert.ok(stages.indexOf(phase === 'settled' ? 'completed' : 'serverGet') < stages.indexOf('reload'))
      if (phase === 'settled') assert.equal(counts.completed, 1)
    }
  } catch {
    mark('probeFailure')
    process.exitCode = 2
  } finally {
    await context.close()
    server.closeAllConnections()
    await new Promise((resolve) => server.close(resolve))
    console.log(JSON.stringify({ engine, version: browser.version(), touch, phase, route, counts, stages }))
    if (counts.pageerror || counts.windowError || counts.resourceError || counts.unhandledRejection)
      process.exitCode ||= 1
  }
}

async function main() {
  assert.ok(process.argv.slice(2).every((flag) => ['--chromium', '--narrow'].includes(flag)))
  const args = 'req -x509 -newkey rsa:2048 -nodes -days 1 -subj /CN=127.0.0.1 -keyout - -out -'
  const pem = execFileSync('openssl', args.split(' '), { stdio: ['ignore', 'pipe', 'ignore'] })
  const env = { ...process.env, NO_PROXY: '127.0.0.1', no_proxy: '127.0.0.1' }
  for (const key of Object.keys(env)) if (/^(https?|all)_proxy$/i.test(key)) delete env[key]
  const browser = await { webkit, chromium }[engine].launch({ headless: true, env })
  try {
    for (const phase of ['inflight', 'during', 'settled']) {
      for (const route of [false, true]) await run(browser, pem, phase, route)
    }
  } finally {
    await browser.close()
  }
}
main().catch(() => {
  console.log(JSON.stringify({ engine, touch, probeFailure: 1 }))
  process.exitCode = 2
})
