// Synthetic E04 revisions only. Keep the same epochs and avoid reconnecting a peer.
// Freeze the workspace clock, leaving Playwright's original 5 s waits unchanged.
import assert from 'node:assert/strict'
import test from 'node:test'
import { withWorkspaceFixture } from '../../frontend/tests/workspace/fixture.mjs'
import { loginWorkspace } from '../../frontend/tests/workspace/login.mjs'

const failedText = '合成的发送失败消息'
const draft = '合成的编辑中草稿'
const west = '另外一台设备的草稿'
const button = (page, name) => page.getByRole('button', { name, exact: true })
const gone = (locator) => locator.waitFor({ state: 'hidden' })
const catalog = '**/api/v2/targets'
const preferences = '**/targets/east/preferences'

function observe() {
  const Native = window.WebSocket
  window.directoryTrace = { events: 0, reads: [], lists: [] }
  window.WebSocket = class extends Native {
    constructor(...args) {
      super(...args)
      if (!this.url.endsWith('/api/v2/events')) return
      this.addEventListener('message', (e) => {
        if (JSON.parse(e.data).type === 'targets.changed') window.directoryTrace.events++
      })
    }
  }
  const request = window.fetch.bind(window)
  window.fetch = (input, options) => {
    const url = new URL(input instanceof Request ? input.url : input, location.href)
    if (url.pathname === '/api/v2/targets') window.directoryTrace.lists.push(performance.now())
    if (url.pathname === '/api/v2/targets/west/active-threads')
      window.directoryTrace.reads.push(performance.now())
    return request(input, options)
  }
}

async function addEmptyPeers({ page, targets, versions, preferences }) {
  for (const id of ['clock-c', 'clock-d', 'clock-e']) {
    targets.push({ ...targets[1], id, label: id })
    versions[id] = { epoch: id + '-epoch', revision: 1 }
    preferences[id] = { ...structuredClone(preferences.west), scope: id.at(-1).repeat(64) }
  }
  await page.route(/\/targets\/clock-[cde]\/(active-threads|threads)(\?.*)?$/, async (route) => {
    const request = route.request()
    const targetId = new URL(request.url()).pathname.split('/').at(-2)
    assert.equal(request.method(), 'GET')
    await route.fulfill({
      json: {
        targetId,
        epoch: versions[targetId].epoch,
        loadedIds: [],
        loadedComplete: true,
        nextCursor: null,
        threads: [],
      },
    })
  })
}

async function run(ctx, kind, sentAt, delay) {
  const { page, controls, preferences: accounts, versions, targets, sessionRow, commandWrites, a } = ctx
  page.setDefaultTimeout(5000)
  ctx.updateAttention(false, undefined, false)
  if (delay === 7500) await addEmptyPeers(ctx)
  await page.addInitScript(observe)
  await page.clock.install()
  await loginWorkspace(ctx)
  const east = targets.find((item) => item.id === 'east')
  const open = async (title, text) => {
    await sessionRow(title).locator('.thread-row').click()
    await page.getByText(text, { exact: true }).waitFor()
    await page.locator('.attach-button:enabled').waitFor()
  }
  const input = page.getByLabel('会话消息输入', { exact: true })
  const retry = page.getByRole('dialog', { name: '重新发送消息？' })
  const failed = button(page, '发送失败')
  await open(a.title, '项目 A 最近消息')
  await controls.waitForLiveSelection('east', a.id)
  await page.clock.pauseAt((await page.evaluate(() => Date.now())) + 1000)
  controls.rejectNext = true
  await input.fill(failedText)
  await page.locator('button.send:enabled').click()
  await failed.waitFor()
  await page.locator('.attach-button:enabled').waitFor()
  await input.fill(draft)

  // Observe the failed send's own 250 ms refresh. It defines the latest
  // directory read. Starting the experiment before this read would race it.
  const reads = () => page.evaluate(() => window.directoryTrace.reads)
  const before = await reads()
  const [initial, threads, peer] = await Promise.all([
    page.waitForResponse(catalog),
    page.waitForResponse('**/targets/east/threads?*'),
    page.waitForResponse('**/targets/west/threads?*'),
    page.clock.runFor(250),
  ])
  assert.ok(initial.ok() && threads.ok() && peer.ok())
  const start = await page.evaluate(() => performance.now())
  const anchor = [...before, start]
  assert.deepEqual(await reads(), anchor)
  await failed.waitFor()
  const offline = kind === 'offline'
  if (offline) {
    await failed.click()
    await retry.waitFor()
  } else {
    await open('项目 B', '项目 B 最近消息')
    await input.fill(west)
  }
  if (sentAt) await page.clock.runFor(sentAt)
  // Opening a row also uses H045 for H086. Count a full refresh only by
  // the unchanged peer's active catalog. Keep the H045 times separately.
  const lists = () => page.evaluate(() => window.directoryTrace.lists)
  const prior = await lists()
  const advance = async (change) => {
    const n = await page.evaluate(() => window.directoryTrace.events)
    change()
    await page.waitForFunction((previous) => window.directoryTrace.events > previous, n)
  }
  await advance(() => {
    if (offline) return controls.setTargetConnection('east', 'offline')
    if (kind === 'account') {
      accounts.east.scope = 'd'.repeat(64)
      versions.east.preferencesRevision = 1
    } else {
      east.configRevision++
      versions.east.revision++
      a.title = '变更后的项目'
    }
    ctx.publish()
  })
  // A second revision must neither preempt the first deadline nor postpone it.
  await page.clock.runFor(delay - 100)
  await advance(() => {
    versions.east.revision++
    ctx.publish()
  })
  await page.clock.runFor(99)
  assert.deepEqual(await reads(), anchor)
  assert.deepEqual(await lists(), prior)
  if (offline) assert.equal(await retry.isVisible(), true)
  else assert.equal(await input.inputValue(), west)
  const [list, preference, directory] = await Promise.all([
    page.waitForResponse(catalog),
    kind === 'account' ? page.waitForResponse(preferences) : null,
    page.waitForResponse('**/targets/west/threads?*'),
    page.clock.runFor(1),
  ])
  assert.ok(list.ok() && directory.ok())
  const deadline = start + sentAt + delay
  assert.deepEqual(await reads(), [...anchor, deadline])
  assert.equal((await lists())[prior.length], deadline)
  const item = (await list.json()).items.find((row) => row.id === 'east')
  assert.equal(item.configRevision, east.configRevision)
  assert.equal(item.connectionState, offline ? 'offline' : 'online')
  if (offline) {
    await gone(retry)
    await gone(failed)
    await gone(sessionRow(a.title))
  } else {
    if (preference) assert.equal((await preference.json()).scope, accounts.east.scope)
    await sessionRow(a.title).waitFor()
    assert.equal(await input.inputValue(), west)
    await page.evaluate((text) => {
      window.stalePreview = false
      new MutationObserver(() => {
        if (document.querySelector('.transcript')?.textContent.includes(text)) window.stalePreview = true
      }).observe(document.body, { childList: true, characterData: true, subtree: true })
    }, failedText)
    await open(a.title, '项目 A 最近消息')
    await page.waitForFunction(
      ({ account, revision }) => {
        const locator = history.state?.codexRcOpenSession
        return locator?.target === 'east' && locator.account === account && locator.revision === revision
      },
      { account: accounts.east.scope, revision: east.configRevision },
    )
    assert.equal(await page.evaluate(() => window.stalePreview), false)
    assert.equal(await failed.count(), 0)
    assert.equal(await input.inputValue(), '')
    assert.equal(await button(page, '恢复上次草稿').count(), 0)
  }
  await page.clock.runFor(251)
  assert.deepEqual(await reads(), [...anchor, deadline])
  assert.deepEqual(
    commandWrites.map(({ action, body }) => [action, body.text]),
    [['message', failedText]],
  )
}

for (const [id, kind, sentAt, delay] of [
  ['W17-120', 'account', 0, 6000],
  ['W17-121', 'config', 0, 6000],
  ['W17-156', 'offline', 0, 6000],
  ['W17-156', 'offline', 5900, 250],
  ['W17-156', 'offline', 0, 7500],
]) {
  test(`${id} W22-110 unchanged epochs, ${kind} at ${sentAt} + ${delay} ms`, () =>
    withWorkspaceFixture((ctx) => run(ctx, kind, sentAt, delay)))
}
