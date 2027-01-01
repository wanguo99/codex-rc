// P5-09 F22-025. Hold a real H015 response across a newer E08 revision.
import assert from 'node:assert/strict'
import { createHash } from 'node:crypto'
import { createRequire } from 'node:module'
import { createInterface } from 'node:readline'

const input = createInterface({ input: process.stdin })[Symbol.asyncIterator]()
const receive = async () => JSON.parse((await input.next()).value)
const button = (root, name) => root.getByRole('button', { name, exact: true })
let stage = 'setup'

async function checkpoint(name) {
  console.log(name)
  assert.equal(await receive(), true)
}

async function exercise(browser, { url, password, digest, session }) {
  const { origin, host, port } = new URL(url)
  assert.match(url, /^https:\/\/127\.0\.0\.1:\d+$/)
  assert.ok(origin === url && Number(port) > 1023 && !['7002', '8001'].includes(port))
  const api = url + '/api/v2/'
  const appearance = api + 'appearance'
  const base = api + 'targets/' + session.target
  const thread = base + '/threads/' + session.threadId
  const events = 'wss://' + host + '/api/v2/events'
  let blocked = false
  let answerURL
  let writes = 0
  let answers = 0
  let peerReads = 0
  let holdNextRead

  // Only the receiving device is delayed. Preserve the server's status, headers and body.
  function pauseRead() {
    const captured = Promise.withResolvers()
    const release = Promise.withResolvers()
    holdNextRead = async (route) => {
      holdNextRead = undefined
      captured.resolve(route.fetch({ maxRedirects: 0, maxRetries: 0, timeout: 10000 }))
      await release.promise
      const response = await captured.promise
      await route.fulfill({ response })
      await response.dispose()
    }
    return { captured: captured.promise, release: release.resolve }
  }

  async function open(writer) {
    const context = await browser.newContext({ ignoreHTTPSErrors: true, serviceWorkers: 'block' })
    let logins = 0
    await context.route('**/*', (route) => {
      const req = route.request()
      const dest = req.url()
      if (new URL(dest).origin === origin) {
        if (!writer && req.method() === 'GET' && dest === appearance) {
          peerReads++
          if (holdNextRead) return holdNextRead(route)
        }
        if (req.method() === 'GET') return route.continue()
        if (req.method() === 'POST' && dest === api + 'auth/login' && ++logins === 1) return route.continue()
        if (req.method() === 'PATCH' && [thread + '/reading', base + '/preferences'].includes(dest))
          return route.continue()
        if (writer && req.method() === 'PUT' && dest === appearance && ++writes <= 4) return route.continue()
        if (!writer && req.method() === 'POST' && dest === answerURL && ++answers === 1)
          return route.continue()
      }
      blocked = true
      return route.abort()
    })
    await context.routeWebSocket(
      (dest) => dest.href !== events,
      (socket) => {
        blocked = true
        return socket.close()
      },
    )
    const page = await context.newPage()
    page.setDefaultTimeout(10000)
    const landing = await page.goto(url + '/login')
    assert.equal(
      createHash('sha256')
        .update(await landing.body())
        .digest('hex'),
      digest,
    )
    await page.fill('#login-name', 'admin')
    await page.fill('#login-password', password)
    const [identity, socket, initial] = await Promise.all([
      page.waitForResponse(api + 'auth/session'),
      page.waitForEvent('websocket', (ws) => ws.url() === events),
      page.waitForResponse(appearance),
      page.locator('button[type=submit]').click(),
    ])
    const actor = await identity.json()
    assert.ok(actor.authenticated && actor.deviceId && actor.user.username === 'admin')
    assert.equal((await initial.json()).revision, 1)
    const entry = page.locator(`.thread-entry[data-thread-id="${session.threadId}"]`)
    await entry.locator('.thread-row').click()
    const popup = page.locator('.interaction-window-stack')
    const question = popup.getByText('Which value?', { exact: true })
    const dot = entry.getByLabel('等待交互')
    const bell = entry.getByLabel('已勿扰')
    const visible = () =>
      Promise.all([question.waitFor(), dot.waitFor(), bell.waitFor({ state: 'detached' })])
    const quiet = () =>
      Promise.all([
        bell.waitFor(),
        popup.waitFor({ state: 'detached' }),
        dot.waitFor({ state: 'detached' }),
        page.locator('.rail-badge, .reader-inline-interaction').waitFor({ state: 'detached' }),
      ])
    return { page, socket, actor, entry, popup, visible, quiet }
  }

  stage = 'two device logins'
  const a = await open(false)
  const b = await open(true)
  assert.notEqual(a.actor.deviceId, b.actor.deviceId)
  assert.equal(a.actor.user.id, b.actor.user.id)
  assert.equal(a.actor.workspace.id, b.actor.workspace.id)
  stage = 'native question on both devices'
  console.log('ready')
  const key = await receive()
  await Promise.all([a.visible(), b.visible()])

  async function toggle(muted, revision) {
    await b.entry.locator('.row-more').click()
    const [event, response] = await Promise.all([
      a.socket.waitForEvent('framereceived', {
        predicate: ({ payload }) => JSON.parse(payload).type === 'mutes.changed',
        timeout: 10000,
      }),
      b.page.waitForResponse((r) => r.url() === appearance && r.request().method() === 'PUT'),
      button(b.entry, muted ? '勿扰' : '取消勿扰').click(),
    ])
    assert.deepEqual(JSON.parse(event.payload), { type: 'mutes.changed', schemaVersion: 2, revision })
    assert.equal(response.status(), 200)
    assert.equal(response.request().postDataJSON().revision, revision - 1)
    const saved = await response.json()
    assert.equal(saved.revision, revision)
    assert.deepEqual(saved.settings.mutedSessions, muted ? [session] : [])
    await (muted ? b.quiet() : b.visible())
    return saved
  }

  stage = 'remote mute closes the existing question'
  const [read, saved] = await Promise.all([a.page.waitForResponse(appearance), toggle(true, 2)])
  assert.deepEqual(await read.json(), saved)
  await a.quiet()
  await checkpoint('muted')

  // A must stay muted even transiently while B unmutes and immediately mutes again.
  const watcher = await a.entry.evaluateHandle((row) => {
    let revived = false
    const observer = new MutationObserver(() => {
      if (
        !row.isConnected ||
        !row.querySelector('.bell') ||
        row.querySelector('.red-dot, .quick-key') ||
        document.querySelector('.interaction-window-stack, .reader-inline-interaction, .rail-badge')
      )
        revived = true
    })
    observer.observe(document.body, { childList: true, subtree: true })
    return (stop) => {
      if (stop) observer.disconnect()
      return revived
    }
  })
  stage = 'hold actual unmuted GET'
  const baseline = peerReads
  const staleRead = pauseRead()
  const [unmuted, oldRequest, old] = await Promise.all([
    toggle(false, 3),
    a.page.waitForRequest(appearance),
    staleRead.captured,
  ])
  assert.equal(oldRequest.method(), 'GET')
  assert.equal(old.status(), 200)
  assert.deepEqual(await old.json(), unmuted)
  stage = 'new mute event before late GET'
  const latest = await toggle(true, 4)
  await a.quiet()
  assert.equal(peerReads, baseline + 1, 'coalesce the newer event into the outstanding read')
  // Stop the retry before it can mask even a brief application of revision 3.
  stage = 'late GET delivered while retry is held'
  const newRead = pauseRead()
  const delivered = a.page.waitForResponse((r) => r.request() === oldRequest)
  const retry = a.page.waitForRequest(appearance)
  staleRead.release()
  const [late, nextRequest, current] = await Promise.all([delivered, retry, newRead.captured])
  assert.deepEqual(await late.json(), unmuted)
  assert.equal(nextRequest.method(), 'GET')
  assert.deepEqual(await current.json(), latest)
  assert.equal(await watcher.evaluate((revived) => revived(false)), false)
  await a.quiet()
  stage = 'apply current mute revision'
  const retried = a.page.waitForResponse((r) => r.request() === nextRequest)
  newRead.release()
  const fresh = await retried
  assert.equal(fresh.status(), 200)
  assert.deepEqual(await fresh.json(), latest)
  await checkpoint('reconciled')
  await a.quiet()
  assert.equal(peerReads, baseline + 2, 'one follow-up GET')
  assert.equal(await watcher.evaluate((revived) => revived(true)), false)

  stage = 'explicit unmute restores the same pending question'
  const [restored, final] = await Promise.all([a.page.waitForResponse(appearance), toggle(false, 5)])
  assert.deepEqual(await restored.json(), final)
  await a.visible()
  await checkpoint('unmuted')
  stage = 'answer once and clear both devices'
  answerURL = thread + '/interactions/' + key + '/responses'
  await button(a.popup, '输入').click()
  await a.popup.getByLabel('Example：其他操作或答案').fill('fixture')
  const [answer] = await Promise.all([a.page.waitForResponse(answerURL), button(a.popup, '提交答案').click()])
  assert.equal(answer.status(), 200)
  for (const device of [a, b]) {
    await device.popup.waitFor({ state: 'detached' })
    await device.entry.getByLabel('等待交互').waitFor({ state: 'detached' })
  }
  assert.equal(writes, 4)
  assert.equal(answers, 1)
  assert.equal(blocked, false)
  console.log('answered')
}

try {
  const { chromium } = createRequire(process.cwd() + '/package.json')('playwright')
  const browser = await chromium.launch({
    args: ['--no-proxy-server', '--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1'],
  })
  try {
    await exercise(browser, await receive())
  } finally {
    await browser.close()
  }
} catch (error) {
  console.error('Mute sync', stage, error.name, error.stack?.match(/rust_mute_sync.mjs:(\d+)/)?.[1])
  process.exitCode = 1
} finally {
  await input.return()
  process.stdin.unref()
}
