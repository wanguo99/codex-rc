// Child probe for the isolated backend pair. Only the parent supplies fixture credentials.
import assert from 'node:assert/strict'
import { createRequire } from 'node:module'
import { stdin } from 'node:process'
import { json } from 'node:stream/consumers'

let stage = 'input'

async function probe() {
  const { url, password } = await json(stdin)
  assert.match(url, /^https:\/\/127\.0\.0\.1:[1-9]\d{0,4}$/)
  const { origin, port, host } = new URL(url)
  assert.ok(origin === url && Number(port) >= 1024 && !['6201', '6202', '7002', '8001'].includes(port))
  assert.ok(typeof password === 'string' && password.length)
  const appearance = url + '/api/v2/appearance'
  const events = 'wss://' + host + '/api/v2/events'
  stage = 'chromium'
  const { chromium } = createRequire(new URL('../frontend/package.json', import.meta.url))('playwright')
  const browser = await chromium.launch({
    args: ['--no-proxy-server', '--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1'],
  })
  try {
    const context = await browser.newContext({ ignoreHTTPSErrors: true, serviceWorkers: 'block' })
    let writes = 0
    let blocked = false
    await context.route('**/*', (route) => {
      const request = route.request()
      const target = new URL(request.url())
      if (target.origin === origin) {
        if (request.method() === 'GET') return route.continue()
        if (request.method() === 'POST' && target.href === url + '/api/v2/auth/login') return route.continue()
        if (request.method() === 'PUT' && target.href === appearance && ++writes === 1)
          return route.continue()
      }
      blocked = true
      return route.abort()
    })
    await context.routeWebSocket(
      (target) => target.href !== events,
      (socket) => {
        blocked = true
        return socket.close()
      },
    )
    const page = await context.newPage()
    page.setDefaultTimeout(15000)
    const response = (method) =>
      page.waitForResponse((r) => r.url() === appearance && r.request().method() === method)
    stage = 'login'
    await page.goto(url + '/login')
    await page.fill('#login-name', 'admin')
    await page.fill('#login-password', password)
    stage = 'workspace'
    // Opening settings while the initial body is still in flight reuses that GET.
    // Observe completion before clicking and require the same request, even on a fast response.
    const [initial, completed, frame] = await Promise.all([
      response('GET'),
      page.waitForEvent('requestfinished', (r) => r.url() === appearance && r.method() === 'GET'),
      page
        .waitForEvent('websocket', (ws) => ws.url() === events)
        .then((ws) => ws.waitForEvent('framereceived')),
      page.locator('button[type=submit]').click(),
    ])
    stage = 'appearance-initial'
    assert.equal(initial.status(), 200)
    assert.ok(completed === initial.request())
    const original = await initial.json()
    assert.deepEqual(original, { revision: 0, settings: null })
    stage = 'workspace-snapshot'
    const snapshot = JSON.parse(frame.payload)
    assert.equal(snapshot.type, 'targets.changed')
    assert.equal(snapshot.schemaVersion, 2)
    assert.ok(snapshot.targets && typeof snapshot.targets === 'object' && !Array.isArray(snapshot.targets))

    const panel = page.getByRole('dialog', { name: '系统设置', exact: true })
    const button = (name) => panel.getByRole('button', { name, exact: true })
    const theme = panel.getByLabel('主题', { exact: true })
    const read = async () => {
      const label = stage
      const [reply] = await Promise.all([
        response('GET'),
        page.getByRole('button', { name: '系统设置', exact: true }).click(),
      ])
      stage = label + '-status'
      assert.equal(reply.status(), 200)
      stage = label + '-tab'
      await panel.getByRole('tab', { name: '外观', exact: true }).click()
      stage = label + '-value'
      return reply.json()
    }
    stage = 'appearance-read'
    const before = await read()
    assert.deepEqual(before, original)
    assert.ok(Number.isSafeInteger(before.revision) && before.revision >= 0)
    const previous = await theme.inputValue()
    const next = previous === 'light' ? 'dark' : 'light'
    stage = 'appearance-write'
    await theme.selectOption(next)
    const [reply] = await Promise.all([response('PUT'), button('保存设置').click()])
    const body = reply.request().postDataJSON()
    assert.equal(body.revision, before.revision)
    assert.equal(body.settings.theme, next)
    // Verify that even a theme-only edit carries all stock account fields, including the five newer ones.
    const fields = [
      'theme',
      'chatWidth',
      'statusFields',
      'renderAllMessages',
      'autoInteractionPopup',
      'mutedSessions',
      'pushFollowsPopup',
      'syncReading',
      'confirmSystemPaste',
      'notifications',
      'terminalPasteEnter',
      'sessionMenuActions',
      'sessionMenuOrder',
      'planStageOrder',
      'chatSwipeLeft',
      'chatButtons',
    ]
    assert.deepEqual(Object.keys(body.settings).sort(), fields.sort())
    stage = 'appearance-feedback'
    const saved = panel.getByRole('status').filter({ hasText: '已保存' })
    const rejected = panel.getByRole('alert').filter({ hasText: '个人设置未确认保存' })
    await (reply.ok() ? saved : rejected).waitFor()
    assert.equal(await (reply.ok() ? rejected : saved).count(), 0)

    stage = 'appearance-readback'
    await button('关闭设置').click()
    await panel.waitFor({ state: 'hidden' })
    const after = await read()
    if (reply.ok()) {
      assert.equal(after.revision, before.revision + 1)
      assert.deepEqual(after, await reply.json())
      for (const key of fields) assert.deepEqual(after.settings[key], body.settings[key])
    } else {
      assert.deepEqual(after, before)
    }
    assert.equal(await theme.inputValue(), reply.ok() ? next : previous)
    assert.equal(writes, 1)
    assert.equal(blocked, false)
    return {
      workspace: true,
      wss: true,
      status: reply.status(),
      before: before.revision,
      after: after.revision,
      feedback: reply.ok() ? 'saved' : 'rejected',
      writes,
      fullSettings: true,
    }
  } finally {
    await browser.close()
  }
}

try {
  console.log(JSON.stringify(await probe()))
} catch {
  // Never print assertions, request bodies, Playwright call logs or private paths.
  console.log(JSON.stringify({ error: stage }))
  process.exitCode = 1
}
