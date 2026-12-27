// One real browser on the disposable HTTPS service started by obs03_page.py.
import assert from 'node:assert/strict'
import { createInterface } from 'node:readline'
import { launchFixtureBrowser } from '../../frontend/tests/fixture-browser.mjs'

const input = createInterface({ input: process.stdin })
const lines = input[Symbol.asyncIterator]()
const read = async () => JSON.parse((await lines.next()).value)
async function sync(stage, values = {}, next = stage) {
  process.stdout.write(JSON.stringify({ stage, ...values }) + '\n')
  if (next) assert.equal((await read()).stage, next)
}
const { origin, cookie, token, targets, labels, epochs, mobile } = await read()
assert.match(origin, /^https:\/\/127\.0\.0\.1:\d+$/)
const browser = await launchFixtureBrowser()
try {
  const page = await browser.newPage({
    ignoreHTTPSErrors: true,
    serviceWorkers: 'block',
    hasTouch: mobile,
    viewport: mobile ? { width: 390, height: 844 } : { width: 1280, height: 720 },
  })
  await page
    .context()
    .addCookies([
      { name: cookie, value: token, url: origin, secure: true, httpOnly: true, sameSite: 'Strict' },
    ])
  page.setDefaultTimeout(30000)
  const writes = [],
    statuses = []
  const marks = { seen: 0, reading: 0 }
  await page.route('**/*', (route) => {
    const req = route.request()
    const url = new URL(req.url())
    if (url.origin !== origin) return route.abort()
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
  await page.goto(origin)
  const rows = page.locator('.thread-row')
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
  const title = await row(labels[0]).locator('.session-title-text').innerText()
  const titles = labels.map((label) => title.replace(labels[0], label))
  const open = async (i, expected) => {
    const [response] = await Promise.all([
      page.waitForResponse((r) => history(r) && r.url().includes('/targets/' + targets[i] + '/')),
      mobile ? row(titles[i]).tap() : row(titles[i]).click(),
    ])
    const url = new URL(response.url())
    assert.equal(url.searchParams.has('cursor'), false)
    assert.equal(response.status(), expected)
    const data = await response.json()
    if (expected === 200) {
      assert.equal(await current.innerText(), titles[i])
      assert.equal(data.targetId, targets[i])
      assert.equal(data.epoch, epochs[i])
      assert.equal(data.threadId, url.pathname.split('/')[6])
      await pane.getByText(labels[i], { exact: true }).waitFor()
      assert.equal(await pane.getByText(labels[1 - i], { exact: true }).count(), 0)
      assert.equal(await alert.count(), 0)
    }
    return url.pathname.split('/')[6]
  }
  const id = await open(0, 200)
  await backToList()
  const sameLocation = () =>
    page.evaluate(
      ({ target, epoch, id }) => {
        const saved = window.history.state?.codexRcOpenSession
        return saved?.target === target && saved?.epoch === epoch && saved?.threadId === id
      },
      { target: targets[1], epoch: epochs[1], id },
    )
  await sync('armed')
  // A catalog refresh can temporarily replace the title before Playwright can
  // sample the warning. Retain both DOM transitions, without retaining text.
  await page.evaluate((expected) => {
    const state = { warned: false, genericTitle: false, retryShown: false, transitions: [] }
    window.obs03 = state
    const observer = new MutationObserver(() => {
      const warning = document.querySelector('.chat .transcript [role=alert]')
      const heading = document.querySelector('.chat-header h2')?.innerText
      const selected = heading === expected ? 'target' : heading === 'Codex RC' ? 'generic' : 'other'
      const step = selected + (warning ? '-alert' : '')
      if (state.transitions.at(-1) !== step && state.transitions.length < 16) state.transitions.push(step)
      state.warned ||= !!warning
      state.genericTitle ||= selected === 'generic'
      state.retryShown ||= !!warning?.querySelector('button')
    })
    observer.observe(document.querySelector('main.chat'), {
      childList: true,
      subtree: true,
      characterData: true,
    })
  }, titles[1])
  assert.equal(await open(1, 409), id)
  await page.waitForFunction(() => window.obs03.warned || window.obs03.genericTitle)
  assert.equal(await pane.getByText(labels[0], { exact: true }).count(), 0)
  const heading = await current.innerText()
  assert.ok([titles[1], 'Codex RC'].includes(heading))
  assert.deepEqual(writes, [])
  await sync(
    'rejected',
    {
      statuses,
      ...(await page.evaluate(() => window.obs03)),
      titleMatched: heading === titles[1],
      locationMatched: await sameLocation(),
    },
    'verified',
  )
  const beforeReopen = statuses.slice()
  const observation = await page.evaluate(() => window.obs03)
  const titleBeforeReopen = (await current.innerText()) === titles[1]
  const locationBeforeReopen = await sameLocation()
  await backToList()
  if (titleBeforeReopen) {
    await open(0, 200)
    await backToList()
  }
  assert.equal(await open(1, 200), id)
  await pane.getByText(labels[1], { exact: true }).waitFor()
  assert.equal(await alert.count(), 0)
  assert.equal(await pane.getByText(labels[0], { exact: true }).count(), 0)
  assert.equal(await current.innerText(), titles[1])
  assert.ok(await sameLocation())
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
      sameThread: true,
    },
    null,
  )
} finally {
  input.close()
  await browser.close()
}
