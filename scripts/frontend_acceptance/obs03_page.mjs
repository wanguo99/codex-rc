// One real browser on the disposable HTTPS service started by obs03_page.py.
import assert from 'node:assert/strict'
import { resolve } from 'node:path'
import { createInterface } from 'node:readline'
import { pathToFileURL } from 'node:url'

const { engine, launchFixtureBrowser } = await import(
  pathToFileURL(resolve(process.argv[2], 'tests/fixture-browser.mjs'))
)

const input = createInterface({ input: process.stdin })
const lines = input[Symbol.asyncIterator]()
const read = async () => JSON.parse((await lines.next()).value)
async function sync(stage, values = {}, next = stage) {
  process.stdout.write(JSON.stringify({ stage, ...values }) + '\n')
  if (next) assert.equal((await read()).stage, next)
}
const { origin, cookie, token, targets, labels, epochs, mobile, cold, expectedOwner } = await read()
assert.match(origin, /^https:\/\/127\.0\.0\.1:\d+$/)
const viewport = mobile ? { width: 390, height: 844 } : { width: 1280, height: 720 }
const browser = await launchFixtureBrowser()
try {
  const page = await browser.newPage({
    ignoreHTTPSErrors: true,
    serviceWorkers: 'block',
    hasTouch: mobile,
    viewport,
  })
  await page
    .context()
    .addCookies([
      { name: cookie, value: token, url: origin, secure: true, httpOnly: true, sameSite: 'Strict' },
    ])
  page.setDefaultTimeout(30000)
  let attempts = 0
  const writes = [],
    statuses = []
  const marks = { seen: 0, reading: 0 }
  await page.route('**/*', (route) => {
    const req = route.request()
    const url = new URL(req.url())
    if (url.origin !== origin) return route.abort()
    if (url.pathname.endsWith('/transcript')) attempts++
    // A visible message may update only the disposable user's read marks.
    if (req.method() === 'PATCH' && targets.includes(url.pathname.split('/')[4])) {
      if (url.pathname.endsWith('/reading')) {
        marks.reading++
        return route.continue()
      }
      if (url.pathname.endsWith('/preferences')) {
        const { data } = req.postDataJSON()
        if (!data.pins.length && !data.manualOrder.length && Object.keys(data.seen).length) {
          marks.seen++
          return route.continue()
        }
      }
    }
    if (req.method() !== 'GET') {
      writes.push(req.method() + ' ' + url.pathname.split('/').at(-1))
      return route.abort()
    }
    return route.continue()
  })
  const history = (response) => new URL(response.url()).pathname.endsWith('/transcript')
  page.on('response', (response) => {
    if (history(response)) statuses.push(response.status())
  })
  const restored = page.waitForResponse((response) => response.url() === origin + '/api/v2/auth/session')
  await page.goto(origin)
  const identity = await (await restored).json()
  assert.ok(identity.authenticated && identity.user?.id && identity.deviceId && identity.workspace?.id)
  const owner = JSON.stringify(['central', identity.deviceId, identity.user.id, identity.workspace.id])
  assert.ok(owner === JSON.stringify(expectedOwner), 'Unexpected synthetic owner')
  const sameLocation = (i, id) =>
    page.evaluate(
      ({ target, epoch, owner, id }) => {
        const saved = window.history.state?.codexRcOpenSession
        return (
          saved?.owner === owner &&
          saved.archived === false &&
          saved.target === target &&
          saved.epoch === epoch &&
          saved.threadId === id
        )
      },
      { target: targets[i], epoch: epochs[i], owner, id },
    )
  // Some simulated touch browsers report zero maxTouchPoints. Check each
  // actual catalog activation instead of inferring the input from that hint.
  await page.evaluate(() => {
    const state = { pointers: [], starts: 0, ends: 0, points: navigator.maxTouchPoints }
    window.obs03Input = state
    for (const type of ['pointerdown', 'touchstart', 'touchend']) {
      document.addEventListener(
        type,
        (event) => {
          if (!event.isTrusted || !event.target.closest?.('.thread-row')) return
          if (type === 'pointerdown') state.pointers.push(event.pointerType)
          else if (type === 'touchstart') state.starts++
          else state.ends++
        },
        true,
      )
    }
  })
  let selections = 0
  async function checkView() {
    assert.deepEqual(page.viewportSize(), viewport)
    const input = await page.evaluate(() => window.obs03Input)
    assert.deepEqual(input.pointers, Array(selections).fill(mobile ? 'touch' : 'mouse'))
    assert.equal(input.starts, mobile ? selections : 0)
    assert.equal(input.ends, mobile ? selections : 0)
    if (!mobile || engine === 'chromium') assert.equal(Boolean(input.points), mobile)
    assert.ok(
      await page.evaluate(
        (touch) =>
          document.querySelector('.workspace')?.classList.contains('mobile-layout') === touch &&
          matchMedia('(pointer: coarse)').matches === touch,
        mobile,
      ),
    )
  }
  const catalogRows = page.locator('.thread-row')
  const rows = cold ? catalogRows.filter({ hasNotText: 'fixture 0000' }) : catalogRows
  const pane = page.locator('.chat .transcript')
  const alert = pane.getByRole('alert')
  const current = page.locator('.chat-header h2')
  const row = (label) => rows.filter({ hasText: label }).first()
  async function backToList() {
    if (!mobile) return
    await page.getByRole('button', { name: '返回会话列表', exact: true }).tap()
    await row(labels[0]).waitFor()
    assert.ok(await page.evaluate(() => !window.history.state?.codexRcOpenSession))
  }
  for (const label of labels) await row(label).waitFor()
  await sync('ready', {}, 'initial')
  if (cold) {
    for (const label of labels)
      await catalogRows.filter({ hasText: label }).filter({ hasText: 'fixture 0000' }).waitFor()
  }
  const coldRows = cold ? await catalogRows.filter({ hasText: 'fixture 0000' }).count() : 0
  assert.equal(coldRows, cold ? 2 : 0)
  const title = await row(labels[0]).locator('.session-title-text').innerText()
  const titles = labels.map((label) => title.replace(labels[0], label))
  const open = async (i, expected) => {
    selections++
    const [response] = await Promise.all([
      page.waitForResponse((r) => history(r) && r.url().includes('/targets/' + targets[i] + '/')),
      mobile ? row(titles[i]).tap() : row(titles[i]).click(),
    ])
    const url = new URL(response.url())
    assert.equal(response.request().method(), 'GET')
    assert.ok((await response.request().headerValue('x-rc-device')) === identity.deviceId)
    assert.equal(url.searchParams.get('archived'), 'false')
    assert.equal(url.searchParams.has('cursor'), false)
    assert.equal(response.status(), expected)
    const data = await response.json()
    if (expected === 200) {
      assert.equal(await current.innerText(), titles[i])
      assert.ok(
        data.targetId === targets[i] &&
          data.epoch === epochs[i] &&
          data.threadId === url.pathname.split('/')[6],
      )
      assert.ok(Array.isArray(data.turns) && data.turns.length > 0)
      await pane.getByText(labels[i], { exact: true }).waitFor()
      assert.equal(await pane.getByText(labels[1 - i], { exact: true }).count(), 0)
      assert.equal(await alert.count(), 0)
    }
    const thread = url.pathname.split('/')[6]
    assert.ok(thread && (await sameLocation(i, thread)))
    await checkView()
    return thread
  }
  const id = await open(0, 200)
  await backToList()
  await sync('armed')
  // A catalog refresh can temporarily replace the title before Playwright can
  // sample the warning. Retain both DOM transitions, without retaining text.
  await page.evaluate(
    ({ expected, previous }) => {
      const state = {
        warned: false,
        genericTitle: false,
        empty: false,
        wrongThread: false,
        retryShown: false,
        transitions: [],
      }
      window.obs03 = state
      const observer = new MutationObserver(() => {
        const warning = document.querySelector('.chat .transcript [role=alert]')
        const heading = document.querySelector('.chat-header h2')?.innerText
        const selected = heading === expected ? 'target' : heading === 'Codex RC' ? 'generic' : 'other'
        const step = selected + (warning ? '-alert' : '')
        if (state.transitions.at(-1) !== step && state.transitions.length < 16) state.transitions.push(step)
        state.warned ||= !!warning?.getClientRects().length && !!warning.textContent.trim()
        const messages = document.querySelectorAll('.chat .transcript .message')
        state.empty ||= selected === 'generic' && !messages.length
        if (selected !== 'other')
          state.wrongThread ||= [...messages].some((item) => item.textContent.includes(previous))
        state.genericTitle ||= selected === 'generic'
        state.retryShown ||= !!warning?.querySelector('button')
      })
      observer.observe(document.querySelector('main.chat'), {
        childList: true,
        subtree: true,
        characterData: true,
      })
    },
    { expected: titles[1], previous: labels[0] },
  )
  assert.equal(await open(1, 409), id)
  // A stale scope can disappear during catalog verification. Only accept a
  // visible warning or the neutral shell with no previous session content.
  const safety = await page.waitForFunction(() => {
    const warning = document.querySelector('.chat .transcript [role=alert]')
    if (warning?.getClientRects().length && warning.textContent.trim()) return 'warning'
    if (
      document.querySelector('.chat-header h2')?.innerText === 'Codex RC' &&
      !document.querySelector('.chat .transcript .message,.chat .composer button[type=submit]:enabled')
    )
      return 'empty'
  })
  const visibleState = await safety.jsonValue()
  await safety.dispose()

  assert.ok(await sameLocation(1, id))
  assert.deepEqual(statuses, [200, 409])
  assert.equal(attempts, statuses.length)
  assert.equal(await pane.getByText(labels[0], { exact: true }).count(), 0)
  const heading = await current.innerText()
  assert.ok([titles[1], 'Codex RC'].includes(heading))
  assert.deepEqual(writes, [])
  await sync(
    'rejected',
    {
      statuses,
      visibleState,
      coldRows,
      ...(await page.evaluate(() => window.obs03)),
      titleMatched: heading === titles[1],
      locationMatched: await sameLocation(1, id),
    },
    'verified',
  )
  const beforeReopen = statuses.slice()
  const observation = await page.evaluate(() => window.obs03)
  const titleBeforeReopen = (await current.innerText()) === titles[1]
  const locationBeforeReopen = await sameLocation(1, id)
  assert.ok(locationBeforeReopen && !observation.wrongThread)
  assert.deepEqual(beforeReopen, [200, 409])
  assert.equal(attempts, beforeReopen.length)
  await checkView()
  await backToList()
  assert.equal(await open(0, 200), id)
  await backToList()
  assert.equal(await open(1, 200), id)
  await pane.getByText(labels[1], { exact: true }).waitFor()
  assert.equal(await alert.count(), 0)
  assert.equal(await pane.getByText(labels[0], { exact: true }).count(), 0)
  assert.equal(await current.innerText(), titles[1])
  assert.ok(await sameLocation(1, id))
  assert.deepEqual(statuses, [200, 409, 200, 200])
  assert.equal(attempts, statuses.length)
  assert.deepEqual(writes, [])
  await sync(
    'recovered',
    {
      beforeReopen,
      titleBeforeReopen,
      locationBeforeReopen,
      observation,
      statuses,
      sessionWrites: writes.length,
      marks,
      alerts: await alert.count(),
      engine,
      version: browser.version(),
      viewport,
      attempts,
      sameIdentity: true,
      sameThread: true,
      input: await page.evaluate(() => window.obs03Input),
    },
    null,
  )
} finally {
  input.close()
  await browser.close()
}
