import assert from 'node:assert/strict'
import { createHash } from 'node:crypto'
import { EventEmitter, once } from 'node:events'
import { readFile } from 'node:fs/promises'
import { join } from 'node:path'
import { setTimeout as delay } from 'node:timers/promises'
import { engine } from './fixture-browser.mjs'
import { withWorkspaceFixture } from './workspace/fixture.mjs'
import { loginWorkspace } from './workspace/login.mjs'

// Optional source-build companion to portable-upgrade.mjs, for distinct JS entries.
// PLAYWRIGHT_BROWSER=chromium node tests/portable-live.mjs OLD_DIST STAGED_DIST [desktop|touch]
// OLD_DIST needs ../../docs/api-v2.json. No packaged-server or sent-command replay coverage.
const [previous, candidate, mode = 'desktop'] = process.argv.slice(2)
assert.ok(previous && candidate && ['desktop', 'touch'].includes(mode) && process.argv.length <= 5)
const touch = mode === 'touch'
const report = JSON.parse(await readFile(join(candidate, 'portable-release.json'), 'utf8'))
assert.equal(report.format, 1)
for (const id of [report.previousCommit, report.commit]) assert.match(id, /^[0-9a-f]{40}$/)
assert.notEqual(report.previousCommit, report.commit)

async function indexHtml(dir, digest) {
  const html = await readFile(join(dir, 'index.html'))
  assert.equal(createHash('sha256').update(html).digest('hex'), digest)
  return html.toString('utf8')
}
const oldHtml = await indexHtml(previous, report.previousIndexSha256)
const newHtml = await indexHtml(candidate, report.currentIndexSha256)
const previousSpec = JSON.parse(await readFile(join(previous, '../../docs/api-v2.json'), 'utf8'))
const oldMarker = 'mode' in previousSpec.components.schemas.DeploymentView.properties
let switched = false

async function checkEntry(page, html) {
  const expected = await page.evaluate((text) => {
    const doc = new DOMParser().parseFromString(text, 'text/html')
    return Array.from(doc.querySelectorAll('script[type=module]'), (el) => el.getAttribute('src'))
  }, html)
  const entry = await page.locator('script[type=module]').getAttribute('src')
  assert.ok(entry)
  assert.deepEqual(expected, [entry])
  return entry
}

// A PATCH or the completion of an already pending GET cannot establish a fresh read.
async function readAfter(page, url, trigger) {
  const reads = new Set()
  function started(req) {
    if (req.method() === 'GET' && req.url() === url) reads.add(req)
  }
  page.on('request', started)
  try {
    const [response] = await Promise.all([
      page.waitForResponse((res) => reads.has(res.request()) && res.ok(), { timeout: 8000 }),
      trigger(),
    ])
    return await response.json()
  } finally {
    page.off('request', started)
  }
}

// The original fixture serves HTTP to the whole context, but routes the events
// socket on the old Page alone. Install an independent route before navigation.
async function newChannel(page, versions, origin) {
  const messages = new EventEmitter()
  const selections = []
  let socket
  let closed = false
  await page.routeWebSocket('**/api/v2/events', (ws) => {
    assert.ok(!socket, 'Unexpected new-tab reconnect')
    assert.equal(ws.url(), origin.replace(/^http/, 'ws') + '/api/v2/events')
    assert.deepEqual(ws.protocols(), ['codex-rc-v2', 'device.fixture-device'])
    socket = ws
    ws.onClose(() => {
      closed = true
    })
    ws.onMessage((raw) => {
      const msg = JSON.parse(raw)
      if (msg.type === 'workbench.visibility') return assert.equal(typeof msg.visible, 'boolean')
      if (msg.type === 'workbench.ping') {
        return ws.send(JSON.stringify({ type: 'workbench.pong', schemaVersion: 2, sequence: msg.sequence }))
      }
      assert.equal(msg.type, 'transcript.subscribe')
      selections.push(msg)
      messages.emit('selection')
    })
    ws.send(
      JSON.stringify({
        type: 'targets.changed',
        schemaVersion: 2,
        targets: versions,
        transcriptRecoveryV1: true,
      }),
    )
  })
  return {
    async selected(target, after) {
      const signal = AbortSignal.timeout(7000)
      const scope = target ? { target, epoch: versions[target].epoch, threadId: 'shared' } : null
      const matches = (msg) => (target ? msg.scope?.target === target : msg.scope === null)
      while (!selections.slice(after).some(matches)) await once(messages, 'selection', { signal })
      const selection = selections.at(-1)
      assert.deepEqual(selection.scope, scope)
      assert.equal(selection.transcriptRecoveryV1, true)
      assert.ok(Number.isSafeInteger(selection.subscription) && selection.subscription > 0)
      return selection
    },
    selections,
    frame({ scope, subscription }, seq, text) {
      assert.ok(socket && !closed)
      const reset = seq === 1
      const item = {
        id: 'upgrade-live',
        type: 'agentMessage',
        status: 'inProgress',
        ...(reset ? { text } : { delta: text }),
      }
      socket.send(
        JSON.stringify({
          type: 'transcript.live',
          schemaVersion: 2,
          subscription,
          targetId: scope.target,
          threadId: scope.threadId,
          epoch: scope.epoch,
          streamId: 'a'.repeat(32),
          seq,
          reset,
          ...(reset ? { resetReason: 'initial' } : { baseSeq: seq - 1 }),
          turns: [{ id: 'turn', status: 'inProgress', hasActivity: true, items: [item] }],
        }),
      )
    },
  }
}

await withWorkspaceFixture(
  async (ctx) => {
    const { page, assetServer, sessionRow, controls, versions } = ctx
    const errors = []
    page.on('pageerror', (error) => errors.push(error.name))
    page.setDefaultTimeout(12000)
    await loginWorkspace(ctx, { previousBuild: true })
    await page.waitForFunction(() => !!navigator.serviceWorker.controller)
    await sessionRow('项目 A').locator('.thread-row').click()
    await controls.waitForLiveSelection('east', 'shared')
    const composer = page.getByRole('textbox', { name: '会话消息输入', exact: true })
    await composer.fill('旧页未发送草稿')
    const oldEntry = await checkEntry(page, oldHtml)
    const marker = page.locator('meta[name=codex-rc-build]')
    if (await marker.count()) assert.equal(await marker.getAttribute('content'), report.previousCommit)
    const prior = controls.eventSocket
    assert.ok(prior)
    await assetServer.switchBuild(candidate)
    switched = true
    await prior.close({ code: 1001 })
    const deadline = Date.now() + 12000
    while (controls.eventSocket === prior && Date.now() < deadline) await delay(50)
    assert.ok(controls.eventSocket && controls.eventSocket !== prior, 'Old page did not reconnect')
    // Hold the replacement socket's first target snapshot until the old selection is retired.
    const replacement = controls.eventSocket
    controls.liveSelection = null
    ctx.publish()
    await controls.waitForLiveSelection('east', 'shared')
    assert.ok(controls.eventSocket === replacement, 'Unexpected old-tab reconnect during subscription')
    assert.deepEqual(controls.liveSelection.scope, {
      target: 'east',
      epoch: versions.east.epoch,
      threadId: 'shared',
    })
    assert.equal(await composer.inputValue(), '旧页未发送草稿')
    const preferences = await readAfter(page, assetServer.origin + '/api/v2/targets/east/preferences', () => {
      versions.east = { epoch: 'fixture-after-upgrade', revision: 1 }
      ctx.publish()
    })
    assert.equal(preferences.targetId, 'east')
    assert.equal(preferences.epoch, versions.east.epoch)
    assert.ok(controls.eventSocket === replacement, 'Unexpected old-tab reconnect during epoch change')
    const fresh = await page.context().newPage()
    fresh.setDefaultTimeout(8000)
    fresh.on('pageerror', (error) => errors.push(error.name))
    try {
      const live = await newChannel(fresh, versions, assetServer.origin)
      const directory = await readAfter(fresh, assetServer.origin + '/api/v2/targets', () =>
        fresh.goto(assetServer.origin, { waitUntil: 'domcontentloaded' }),
      )
      assert.deepEqual(directory.items.map((item) => item.id).sort(), ['east', 'west'])
      assert.equal(await fresh.locator('meta[name=codex-rc-build]').getAttribute('content'), report.commit)
      const entry = await checkEntry(fresh, newHtml)
      assert.ok(entry && oldEntry && entry !== oldEntry)
      await fresh.waitForFunction(() => !!navigator.serviceWorker.controller)
      assert.equal(
        await fresh.evaluate(async () => (await navigator.serviceWorker.ready).scope),
        assetServer.origin + '/',
      )
      const pane = fresh.locator('.transcript')
      let previousRow
      async function select(target, name) {
        const row = fresh.locator('.thread-row').filter({ hasText: '项目 ' + name })
        if (touch && previousRow) {
          const back = fresh.getByTitle('返回会话列表', { exact: true })
          const beforeBack = live.selections.length
          await back.tap()
          await previousRow.waitFor()
          assert.equal(await previousRow.getAttribute('aria-current'), 'true')
          assert.equal(await fresh.locator('.thread-row[aria-current=true]').count(), 1)
          await live.selected(null, beforeBack)
        }
        const after = live.selections.length
        if (touch) await row.tap()
        else await row.click()
        await fresh.getByRole('heading', { name: '项目 ' + name, exact: true }).waitFor()
        await pane.getByText('项目 ' + name + ' 最近消息', { exact: true }).waitFor()
        if (!touch) {
          assert.equal(await row.getAttribute('aria-current'), 'true')
          assert.equal(await fresh.locator('.thread-row[aria-current=true]').count(), 1)
        }
        previousRow = row
        return live.selected(target, after)
      }
      const first = await select('east', 'A')
      const west = await select('west', 'B')
      const current = await select('east', 'A')
      assert.ok(first.subscription < west.subscription && west.subscription < current.subscription)
      assert.equal(await pane.getByText('项目 B 最近消息', { exact: true }).count(), 0)
      live.frame(current, 1, '新页即时')
      const message = pane.locator('.message.agent').filter({ hasText: '新页即时' })
      await message.waitFor()
      live.frame(first, 2, '旧订阅')
      live.frame(current, 2, '追加')
      live.frame(current, 2, '追加')
      live.frame(current, 3, '完成')
      await message.getByText('新页即时追加完成', { exact: true }).waitFor()
      assert.equal(await message.count(), 1)
      assert.equal(
        await pane
          .locator('.message.agent')
          .filter({ hasText: /新页即时|追加|完成|旧订阅/ })
          .count(),
        1,
      )
      assert.equal(await pane.getByText('旧订阅', { exact: false }).count(), 0)
      assert.equal(live.selections.at(-1), current)
      assert.deepEqual(
        live.selections.filter((msg) => msg.scope),
        [first, west, current],
      )
      assert.equal(await page.getByText('新页即时', { exact: false }).count(), 0)
      assert.equal(await page.locator('script[type=module]').getAttribute('src'), oldEntry)
      assert.ok(controls.eventSocket === replacement, 'Unexpected old-tab reconnect while using new tab')
      assert.deepEqual(errors, [])
    } finally {
      await fresh.close()
    }
    assert.equal(ctx.commandWrites.length, 0)
    assert.equal(ctx.interactionWrites.length, 0)
    assert.equal(ctx.lifecycleWrites.length, 0)
    assert.deepEqual(
      ctx.writes.filter((path) => /\/(messages|interrupt|responses)$/.test(path)),
      [],
    )
    assert.deepEqual(errors, [])
  },
  {
    assets: previous,
    serviceWorkers: true,
    holdVersions: () => switched,
    ...(touch && { hasTouch: true, viewport: { width: 390, height: 844 } }),
    deployment: () => (!switched && oldMarker ? { mode: 'central', apiVersion: 2 } : undefined),
  },
)
console.log(
  'PASS',
  engine,
  mode,
  report.previousCommit,
  report.commit,
  'new-tab subscription, live text and no command writes',
)
