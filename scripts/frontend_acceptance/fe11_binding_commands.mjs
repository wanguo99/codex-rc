// The old H086 has completed on the synthetic server. Delay only delivery
// to the application and hold the new active directory, never a mutation.
import assert from 'node:assert/strict'
import test from 'node:test'
import { withWorkspaceFixture } from '../../frontend/tests/workspace/fixture.mjs'
import { loginWorkspace } from '../../frontend/tests/workspace/login.mjs'

function observe() {
  const fetch = window.fetch.bind(window)
  const trace = (window.bindingTrace = { writes: [], pages: [], subscriptions: [], changes: 0, frames: 0 })
  const Socket = window.WebSocket
  window.WebSocket = class extends Socket {
    constructor(...args) {
      super(...args)
      if (this.url.endsWith('/api/v2/events'))
        this.addEventListener('message', (event) => {
          const { type } = JSON.parse(event.data)
          if (type === 'targets.changed') trace.changes++
          if (type === 'transcript.live') trace.frames++
        })
    }
    send(body) {
      if (this.url.endsWith('/api/v2/events')) {
        const packet = JSON.parse(body)
        if (packet.type === 'transcript.subscribe') trace.subscriptions.push(packet)
      }
      return super.send(body)
    }
  }
  window.fetch = async (input, init) => {
    const url = new URL(input instanceof Request ? input.url : input, location.href)
    const path = url.pathname.split('/api/v2/targets/east/')[1]
    const method = init?.method ?? input.method ?? 'GET'
    if (method !== 'GET' && /^threads\/shared\/(settings|messages|interrupt)$/.test(path))
      trace.writes.push([method, path])
    const old = path === 'threads/shared/control' && trace.armed && !trace.old
    // Never stall H080. Its cancellation may be waiting for this response
    // before the replacement can start H052 in the same refresh.
    const directory = trace.directory && path === 'active-threads' && trace.allowActive-- <= 0
    if (!old && !directory) return fetch(input, init)
    const gate = { signal: init?.signal ?? input.signal, path }
    if (old) trace.old = gate
    const response = await fetch(input, init)
    if (old) gate.thread = (await response.clone().json()).thread.id
    else {
      if (!trace.directory || gate.signal?.aborted) return response
      trace.pages.push(gate)
    }
    await new Promise((resolve) => (gate.release = resolve))
    gate.returned = true
    return response
  }
}

// Deliberately retain identical turn, item and execution IDs across bindings.
async function frame(ctx, selection, label) {
  const { page, controls } = ctx
  const { scope, subscription } = selection
  const received = await page.evaluate(() => window.bindingTrace.frames)
  controls.eventSocket.send(
    JSON.stringify({
      type: 'transcript.live',
      schemaVersion: 2,
      subscription,
      targetId: scope.target,
      epoch: scope.epoch,
      threadId: scope.threadId,
      reset: true,
      turns: [
        {
          id: 'turn',
          status: 'inProgress',
          hasActivity: true,
          items: [{ id: 'streamed-reply', type: 'agentMessage', status: 'inProgress', text: label + '正文' }],
        },
      ],
      activity: {
        turnId: 'turn',
        items: [
          {
            id: 'running',
            type: 'commandExecution',
            text: '合成命令',
            status: 'inProgress',
            output: label + '执行',
          },
        ],
      },
    }),
  )
  await page.waitForFunction((n) => window.bindingTrace.frames > n, received)
}

async function verify(ctx, change, action) {
  const { page, controls, preferences, targets, versions, a, sessionRow, commandWrites, settingsWrites } = ctx
  const account = change === 'account'
  const target = targets.find((x) => x.id === 'east')
  const stop = action === 'interrupt' || action === 'stop dialog'
  const pending = ['interrupt', 'settings', 'messages'].includes(action)
  const records = action === 'operation history'
  const live = action === 'execution'
  const receipt = crypto.randomUUID()
  if (records)
    ctx.commandRecords.push({
      targetId: 'east',
      threadId: 'shared',
      reviewed: false,
      operationId: receipt,
      action: 'settings',
      state: 'unknown',
    })
  const requests = []
  page.on('request', (req) => {
    if (
      req.method() !== 'GET' &&
      /\/targets\/east\/threads\/shared\/(settings|interrupt|messages)$/.test(req.url())
    )
      requests.push([req.method(), new URL(req.url()).pathname.split('/').at(-1)])
  })
  ctx.updateAttention(false, undefined, false)
  versions.east.preferencesRevision = 1
  if (stop) Object.assign(a, { status: 'active', activeTurnId: 'original' })
  page.setDefaultTimeout(8000)
  await page.addInitScript(observe)
  await page.clock.install()
  await loginWorkspace(ctx)
  await sessionRow(a.title).locator('.thread-row').click()
  await page.getByText('项目 A 最近消息', { exact: true }).waitFor()
  await controls.waitForLiveSelection('east', a.id)
  if (!records) await page.locator('.attachment-upload-toggle:enabled').waitFor()
  const editor = page.getByLabel('会话消息输入', { exact: true })
  await editor.fill('换绑前的合成草稿')
  const settings = page.getByRole('dialog', { name: '模型与权限设置' })
  const confirm = page.getByRole('dialog', { name: '停止当前任务？' })
  const text = (value) => page.getByText(value, { exact: true })
  if (stop) {
    await page.locator('.composer-stop:enabled').click()
    await confirm
      .getByRole('button', { name: '确认停止', exact: true })
      .and(page.locator(':enabled'))
      .waitFor()
  } else if (records) {
    await page.getByRole('button', { name: '核对上次操作', exact: true }).click()
    await page.getByRole('dialog', { name: '会话操作记录' }).getByText(receipt, { exact: true }).waitFor()
  } else if (live) {
    await page.getByRole('switch', { name: '实时执行记录', exact: true }).click()
    await page.waitForFunction(() => window.bindingTrace.subscriptions.at(-1).activity)
    await frame(ctx, await page.evaluate(() => window.bindingTrace.subscriptions.at(-1)), '旧端')
    await text('旧端正文').waitFor()
    await text('旧端执行').waitFor()
  } else if (action !== 'messages') {
    await page.getByRole('button', { name: '模型与权限：fixture-model' }).click()
    await settings.locator('select').first().selectOption('fixture-next')
    await settings
      .getByRole('button', { name: '应用模型', exact: true })
      .and(page.locator(':enabled'))
      .waitFor()
  }
  await page.clock.pauseAt((await page.evaluate(() => Date.now())) + 1000)
  if (pending) {
    // The selection can finish a background read while Playwright waits
    // for the button. Arm in capture, immediately before the Vue handler.
    await page.evaluate((action) => {
      const event = action === 'messages' ? 'keydown' : 'click'
      document.addEventListener(
        event,
        () => {
          window.bindingTrace.armed = true
        },
        { capture: true, once: true },
      )
    }, action)
    if (stop) await confirm.getByRole('button', { name: '确认停止', exact: true }).click()
    else if (action === 'settings')
      await settings.getByRole('button', { name: '应用模型', exact: true }).click()
    else await editor.press('Enter')
    await page.waitForFunction(() => !!window.bindingTrace.old?.release)
  }
  const previous = await page.evaluate((account) => {
    const t = window.bindingTrace
    t.directory = true
    // The active projection starts the first preferences read. The next
    // projection is the replacement's recheck and must stay in flight.
    t.allowActive = Number(account)
    return {
      thread: t.old?.thread,
      aborted: t.old?.signal.aborted,
      changes: t.changes,
      selection: t.subscriptions.at(-1),
    }
  }, account)
  if (pending) {
    assert.equal(previous.aborted, false)
    assert.equal(previous.thread, a.id)
  } else assert.equal(previous.selection.scope.threadId, a.id)
  assert.equal(previous.selection.scope.epoch, versions.east.epoch)
  if (account) {
    preferences.east.scope = 'd'.repeat(64)
    versions.east.preferencesRevision++
  } else {
    target.configRevision++
    // Force the environment read without changing the selected epoch.
    versions.west.epoch = 'peer-2'
  }
  versions.east.revision++
  a.title = '新授权目录'
  ctx.publish()
  await page.waitForFunction((n) => window.bindingTrace.changes > n, previous.changes)
  await page.clock.runFor(6800)
  await page.waitForFunction(
    ({ account, revision }) => {
      const v = history.state?.codexRcOpenSession
      const t = window.bindingTrace
      return (
        v?.revision === revision &&
        (!account || v.account === account) &&
        t.subscriptions.at(-1)?.scope === null
      )
    },
    { account: account ? preferences.east.scope : null, revision: target.configRevision },
  )
  const activeHeld = () =>
    window.bindingTrace.pages.some((g) => g.path === 'active-threads' && g.release && !g.signal.aborted)
  // Let deferred refresh work run after the preference response and the
  // preceding catalog have both settled, even on a slow local connection.
  for (let i = 0; i < 16 && !(await page.evaluate(activeHeld)); i++) await page.clock.runFor(200)
  await page.waitForFunction(activeHeld)
  const held = await page.evaluate(() => {
    const t = window.bindingTrace
    const result = {
      dialog: document.querySelectorAll('[role=dialog]').length,
      enabled: document.querySelectorAll(
        '.composer textarea:enabled,.composer-stop:enabled,.attachment-upload-toggle:enabled,button.send:enabled',
      ).length,
      cancelled: t.old?.signal.aborted,
    }
    t.old?.release()
    return result
  })
  if (pending) await page.waitForFunction(() => window.bindingTrace.old.returned)
  await page.clock.runFor(350)
  // A PATCH/POST which fails after dispatch is still a failure here.
  const attempts = async () => ({
    fetch: await page.evaluate(() => window.bindingTrace.writes),
    requests,
    settings: settingsWrites.length,
    commands: commandWrites.length,
  })
  const empty = { fetch: [], requests: [], settings: 0, commands: 0 }
  assert.deepEqual(await attempts(), empty, 'the old H086 must not dispatch a command')
  if (pending) assert.deepEqual(held, { dialog: 0, enabled: 0, cancelled: true })
  else {
    assert.equal(held.dialog, 0)
    assert.equal(held.enabled, 0)
    assert.equal(await settings.count(), 0)
  }
  assert.equal(await sessionRow('项目 B').count(), 1)
  assert.equal(await sessionRow(a.title).count(), 0)
  if (records) {
    assert.equal(await text(receipt).count(), 0)
    // The replacement's synthetic H086 has no operation on the original account.
    const original = ctx.commandRecords.findIndex((item) => item.operationId === receipt)
    assert.notEqual(original, -1)
    ctx.commandRecords.splice(original, 1)
  }
  if (live) {
    await page.evaluate(() => {
      const inspect = () => {
        if (/旧端|迟到/.test(document.querySelector('.transcript')?.textContent))
          window.bindingTrace.stale = true
      }
      window.bindingTrace.stale = false
      new MutationObserver(inspect).observe(document.body, {
        childList: true,
        subtree: true,
        characterData: true,
      })
      inspect()
    })
    await frame(ctx, previous.selection, '迟到挂起')
    await page.clock.runFor(80)
  }
  const fresh = page.waitForResponse('**/targets/east/threads/shared/control')
  await page.evaluate(() => {
    window.bindingTrace.directory = false
    for (const g of window.bindingTrace.pages) g.release()
  })
  await page.clock.runFor(6900)
  assert.equal((await (await fresh).json()).thread.id, a.id)
  await sessionRow(a.title).waitFor()
  await page.locator('.attachment-upload-toggle:enabled').waitFor()
  await controls.waitForLiveSelection('east', a.id)
  assert.notEqual(controls.liveSelection.subscription, previous.selection.subscription)
  assert.equal(await editor.inputValue(), '')
  assert.deepEqual(await attempts(), empty, 'reauthorization must not replay the old command')
  await editor.fill('新授权的合成草稿')
  await page.locator('button.send:enabled').waitFor()
  if (live) {
    const current = controls.liveSelection
    assert.equal(current.activity, true)
    await frame(ctx, previous.selection, '迟到重绑')
    await page.clock.runFor(100)
    await frame(ctx, current, '新端')
    await text('新端正文').waitFor()
    await text('新端执行').waitFor()
    versions.east.epoch = 'east-epoch-v2'
    ctx.publish()
    await page.clock.runFor(7200)
    await page.waitForFunction(
      (epoch) => window.bindingTrace.subscriptions.at(-1).scope?.epoch === epoch,
      versions.east.epoch,
    )
    const next = await page.evaluate(() => window.bindingTrace.subscriptions.at(-1))
    assert.notEqual(next.subscription, current.subscription)
    await frame(ctx, current, '迟到换代')
    await page.clock.runFor(100)
    await frame(ctx, next, '新代次')
    await text('新代次正文').waitFor()
    assert.equal(await page.evaluate(() => window.bindingTrace.stale), false)
  }
}
for (const change of ['account', 'configuration']) {
  for (const [action, id] of [
    ['settings', 'W20-197'],
    ['interrupt', 'W17-206'],
    ['messages', change === 'account' ? 'W17-120' : 'W17-121'],
    ['open settings', 'W20-189'],
    ['operation history', 'W21-008'],
    ['stop dialog', 'W17-205'],
    ['execution', 'W14-016/W22-040'],
  ])
    test('W08-032/' + id + ' isolate ' + action + ' on ' + change + ' replacement', () =>
      withWorkspaceFixture((ctx) => verify(ctx, change, action)),
    )
}
