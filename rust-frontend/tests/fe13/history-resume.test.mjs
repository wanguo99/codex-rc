import assert from 'node:assert/strict'
import test from 'node:test'
import { withWorkspaceFixture } from '../workspace/fixture.mjs'
import { loginWorkspace } from '../workspace/login.mjs'

const button = (root, name) => root.getByRole('button', { name, exact: true })
const target = '/api/v2/targets/west'
const id = 'older-id'
const restore = target + '/threads/' + id + '/resume'
const operations = target + '/operations?threadId=' + id
const permission = ['/api/v2/targets', target + '/pending', operations]
const receipt = (operationId, state) => ({
  action: 'resume',
  targetId: 'west',
  threadId: id,
  operationId,
  state,
  reviewed: false,
  updatedAt: 1,
  deleteBlock: null,
})
const path = (q) => {
  const url = new URL(q.url())
  return url.pathname + url.search
}

function observe(page) {
  const calls = []
  const errors = []
  // Record how many target calls had started when each response
  // arrived. An older read or a reply after the next step cannot count.
  const replied = new Map()
  page.on('response', (r) => replied.set(r.request(), calls.length))
  page.on('request', (request) => {
    if (path(request).startsWith('/api/v2/targets')) calls.push(request)
  })
  page.on('pageerror', (e) => errors.push(e.name))
  const writes = () =>
    calls.filter(
      (q) =>
        q.method() !== 'GET' && !(q.method() === 'PATCH' && /\/(preferences|reading)(?:\?|$)/.test(path(q))),
    )
  const restored = () => writes().filter((q) => path(q) === restore)

  async function checkAccess(from, post, expected) {
    const reads = calls.slice(from, post ? calls.indexOf(post) : undefined)
    let last = -1
    const data = []
    for (const url of permission) {
      const previous = reads[last]
      last = reads.findIndex(
        (q, n) =>
          n > last &&
          q.method() === 'GET' &&
          path(q) === url &&
          (!previous || replied.get(previous) <= from + n),
      )
      assert.notEqual(last, -1, 'Missing fresh read ' + url)
      assert.equal(reads[last].headers()['x-rc-device'], 'fixture-device')
      const response = await reads[last].response()
      assert.equal(response.status(), 200)
      data.push(await response.json())
    }
    if (post)
      assert.ok(
        replied.get(reads[last]) <= calls.indexOf(post),
        'Wait for operation reconciliation before H105',
      )
    const [directory, pending, history] = data
    const west = directory.items.find((t) => t.id === 'west')
    assert.deepEqual([west.manageable, west.connectionState], [true, 'online'])
    assert.deepEqual(
      [pending.targetId, pending.epoch, pending.complete, pending.items],
      ['west', 'west-epoch', true, []],
    )
    assert.deepEqual(history.items, expected)
  }
  return { calls, errors, writes, restored, checkAccess }
}

// A background H045 can already be in flight while the button becomes busy.
// Tag only the next directory read initiated by this click. The fixture
// denies this request alone and preserves its real device header.
async function denyRetry(page, resume, activate, targets) {
  const url = '/api/v2/targets'
  const flag = 'x-fixture-resume-check'
  await resume.evaluate(
    (el, { url, flag }) => {
      el.addEventListener(
        'click',
        () => {
          const send = window.fetch.bind(window)
          window.fetch = (input, init) => {
            if (init?.method !== 'GET' || new URL(input, location.href).pathname !== url)
              return send(input, init)
            window.fetch = send
            const headers = new Headers(init.headers)
            headers.set(flag, '1')
            return send(input, { ...init, headers })
          }
        },
        { capture: true, once: true },
      )
    },
    { url, flag },
  )
  const items = targets.map((t) => (t.id === 'west' ? { ...t, manageable: false } : t))
  const tagged = (req) => req.headers()[flag] === '1'
  const reject = (route) => (tagged(route.request()) ? route.fulfill({ json: { items } }) : route.fallback())
  await page.route('**' + url, reject)
  try {
    const [reply] = await Promise.all([
      page.waitForResponse((r) => path(r) === url && tagged(r.request())),
      activate(resume),
    ])
    assert.equal(reply.request().headers()['x-rc-device'], 'fixture-device')
    assert.equal(reply.status(), 200)
    assert.equal((await reply.json()).items.find((t) => t.id === 'west').manageable, false)
  } finally {
    await page.unroute('**' + url, reject)
  }
}

async function exercise(ctx, touch, state) {
  const { page, sessionRow, commandRecords } = ctx
  page.setDefaultTimeout(6000)
  ctx.updateAttention(false, undefined, false)
  const activate = (el) => (touch ? el.tap() : el.click())
  const { calls, errors, writes, restored, checkAccess } = observe(page)
  const resume = button(page, '恢复会话')
  const article = sessionRow('历史项目')
  const editor = page.getByLabel('会话消息输入', { exact: true })
  const alert = page.locator('.reader-lifecycle [role=alert]')
  const code = page.locator('.reader-lifecycle .receipt-id')
  async function readOnly(allowed) {
    assert.ok(await page.getByRole('heading', { name: '历史项目', exact: true }).isVisible())
    assert.equal(await article.count(), 1)
    assert.equal(await article.getAttribute('data-thread-id'), id)
    assert.match(await article.locator('.thread-meta').textContent(), /^未加载/)
    assert.equal(await editor.count(), 0)
    assert.equal(await button(page, '发送').count(), 0)
    assert.equal(await button(page, '接入会话').count(), 0)
    assert.ok(await resume.isVisible())
    assert.equal(await resume.isEnabled(), allowed)
  }

  await loginWorkspace(ctx)
  await activate(page.getByRole('button', { name: /加载更多会话/ }))
  await activate(article.locator('.thread-row'))
  await resume.waitFor()
  await page.getByText('项目 B 最近消息', { exact: true }).waitFor()
  await readOnly(true)
  assert.equal(restored().length, 0)

  // Both H105 requests reach a synthetic service. Hold the response while
  // checking the pending UI, device, epoch and the completed read sequence.
  async function submit(records, outcome) {
    const release = Promise.withResolvers()
    await page.route(
      '**' + restore,
      async (route) => {
        await release.promise
        if (!outcome) return route.fallback()
        const result = receipt(route.request().postDataJSON().operationId, outcome)
        commandRecords.push(result)
        return route.fulfill({ status: 200, json: result })
      },
      { times: 1 },
    )
    const before = calls.length
    try {
      const [post] = await Promise.all([page.waitForRequest('**' + restore), activate(resume)])
      assert.equal(post.method(), 'POST')
      assert.equal(post.headers()['x-rc-device'], 'fixture-device')
      const body = post.postDataJSON()
      assert.deepEqual(body, { operationId: body.operationId, connectionEpoch: 'west-epoch' })
      assert.match(body.operationId, /^[\da-f]{8}(?:-[\da-f]{4}){3}-[\da-f]{12}$/)
      await code.waitFor()
      await readOnly(false)
      assert.equal(await code.textContent(), body.operationId)
      assert.ok(await button(page, '核对恢复操作').isDisabled())
      await checkAccess(before, post, records)
      assert.equal(restored().length, outcome ? 1 : 2)
      return post
    } finally {
      release.resolve()
    }
  }
  // A failed attempt must survive a new catalog projection. A changed title
  // on a different row provides a rendering barrier, including on mobile.
  async function refreshUnloaded() {
    const marker = '已核验活动目录'
    ctx.b.title = marker
    ctx.versions.west.revision++
    const response = page.waitForResponse('**' + target + '/active-threads')
    ctx.publish()
    const active = await (await response).json()
    assert.deepEqual([active.targetId, active.epoch, active.loadedComplete], ['west', 'west-epoch', true])
    assert.ok(!active.loadedIds.includes(id) && !active.threads.some((row) => row.id === id))
    await sessionRow(marker).waitFor({ state: 'attached' })
  }
  // The backend records unknown for RPC failure after dispatch. Rejected
  // is a separate control where the service refused before native dispatch.
  const first = await submit([], state)
  const answer = await first.response()
  assert.equal(answer.status(), 200)
  const original = await answer.json()
  assert.deepEqual(original, receipt(first.postDataJSON().operationId, state))
  const historyUrl = target + '/operations/' + original.operationId
  const expected = [original]
  if (state === 'unknown') {
    await alert.filter({ hasText: '操作结果待核对，请勿重复提交。' }).waitFor()
    const check = button(page, '核对恢复操作')
    await readOnly(false)
    const automatic = await page.waitForResponse('**' + historyUrl)
    assert.deepEqual(await automatic.json(), original)
    assert.equal(automatic.request().method(), 'GET')
    assert.equal(automatic.request().headers()['x-rc-device'], 'fixture-device')
    await refreshUnloaded()
    await readOnly(false)
    const [lookup] = await Promise.all([page.waitForResponse('**' + operations), activate(check)])
    assert.deepEqual((await lookup.json()).items, [original])
    await page.getByRole('button', { name: '核对恢复操作', exact: true, disabled: false }).waitFor()
    assert.equal(await code.textContent(), original.operationId)
    await readOnly(false)
    assert.equal(restored().length, 1)

    await activate(button(page, '当前会话更多操作'))
    await activate(button(ctx.menu, '核对管理操作'))
    const panel = page.getByRole('dialog', { name: '会话操作记录', exact: true })
    const row = panel.locator('.operation-history-item').filter({ hasText: original.operationId })
    await row.getByText('结果未知', { exact: true }).waitFor()
    page.once('dialog', (d) => d.accept())
    const [reviewed] = await Promise.all([
      page.waitForResponse('**' + historyUrl + '/review'),
      activate(button(row, '已在原终端核对')),
    ])
    assert.equal(reviewed.request().method(), 'POST')
    assert.deepEqual(reviewed.request().postDataJSON(), {})
    assert.deepEqual(await reviewed.json(), { ...receipt(original.operationId, 'unknown'), reviewed: true })
    await row.getByText('结果未知 · 已人工核对', { exact: true }).waitFor()
    await activate(button(panel, '关闭操作记录'))
    await panel.waitFor({ state: 'detached' })
    expected[0] = { ...original, reviewed: true }
    assert.deepEqual(
      commandRecords.find((r) => r.operationId === original.operationId),
      expected[0],
    )
    await readOnly(true)
    // A review clears the block. A later H045 denial must still prevent H105.
    await denyRetry(page, resume, activate, ctx.targets)
    await alert.filter({ hasText: '当前设备没有此操作权限。' }).waitFor()
  } else {
    await alert.filter({ hasText: '后台未执行此操作，请刷新会话状态。' }).waitFor()
    await readOnly(true)
    await refreshUnloaded()
    await readOnly(true)
    // An unsettled operation appeared on another device after the first reply.
    const peer = receipt(crypto.randomUUID(), 'unknown')
    commandRecords.push(peer)
    expected.push({ ...peer })
    const before = calls.length
    await activate(resume)
    await alert.filter({ hasText: '请先核对上次会话操作。' }).waitFor()
    await checkAccess(before, null, expected)
    await readOnly(true)
    peer.reviewed = true
    expected[1].reviewed = true
  }
  await code.waitFor({ state: 'detached' })
  await readOnly(true)
  assert.equal(restored().length, 1)

  // Only another explicit action may start a new operation. The unmodified
  // workspace fixture publishes the original row as loaded on this attempt.
  const second = await submit(expected)
  const success = await second.response()
  assert.equal(success.status(), 200)
  const value = await success.json()
  assert.deepEqual(
    [value.targetId, value.threadId, value.operationId, value.action, value.state],
    ['west', id, second.postDataJSON().operationId, 'resume', 'confirmed'],
  )
  await resume.waitFor({ state: 'detached' })
  await editor.waitFor()
  await editor.fill('仅保留草稿')
  await page.locator('button.send:enabled').waitFor()
  assert.match(await article.locator('.thread-meta').textContent(), /^空闲/)
  assert.equal(await article.locator('.thread-row').getAttribute('aria-current'), 'true')
  assert.equal(await alert.count(), 0)
  assert.equal(restored().length, 2)
  await ctx.controls.waitForLiveSelection('west', id)
  assert.equal(ctx.controls.liveSelection.scope.epoch, 'west-epoch')
  assert.equal(
    new Set([...expected.map((item) => item.operationId), second.postDataJSON().operationId]).size,
    expected.length + 1,
  )
  assert.deepEqual(
    writes().map(path),
    state === 'unknown' ? [restore, historyUrl + '/review', restore] : [restore, restore],
  )
  assert.deepEqual(ctx.lifecycleWrites, [{ path: restore, body: second.postDataJSON() }])
  assert.deepEqual([ctx.commandWrites, ctx.interactionWrites, errors], [[], [], []])
}

for (const hasTouch of [false, true]) {
  const viewport = hasTouch ? { width: 390, height: 844 } : { width: 1360, height: 840 }
  for (const state of ['unknown', 'rejected']) {
    test(
      'F10-007 W10-042/044–046' +
        (state === 'unknown' ? '/048' : '') +
        ' historical resume stays read-only until a fresh explicit attempt · ' +
        state +
        ' · ' +
        (hasTouch ? 'touch' : 'desktop'),
      () =>
        withWorkspaceFixture((ctx) => exercise(ctx, hasTouch, state), {
          hasTouch,
          viewport,
          holdVersions: () => true,
        }),
    )
  }
}
