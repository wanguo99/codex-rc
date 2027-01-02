// Same dist, disposable account. Hold real responses at the browser boundary.
// No target, session or terminal exists, including when the preference is visible.
import assert from 'node:assert/strict'
import { isDeepStrictEqual as same } from 'node:util'
import { api, button, check, fixture, login, mode, origin, pair, password } from './registry_fixture.mjs'

const path = api + 'appearance'
const full = mode === 'python'
const layoutKeys = [
  'chatButtons',
  'chatSwipeLeft',
  'sessionMenuActions',
  'sessionMenuOrder',
  'planStageOrder',
]
const defaults = ['plan', 'terminal', 'planMode']
const names = ['工作计划按钮', 'SSH 终端按钮', 'Plan 模式开关']
function waitFor(page, method = 'GET') {
  const waiting = page.waitForResponse((r) => r.url() === path && r.request().method() === method)
  // Any failed assertion will close both pages while a subsequent response may still be pending.
  waiting.catch(() => {})
  return waiting
}
const tick = (page) =>
  page.evaluate(() => new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(done))))
const permit = (req) => req.method() === 'PUT' && req.url() === path
const frame = (revision) => ({ type: 'mutes.changed', schemaVersion: 2, revision })

async function setup(page, activate) {
  const requests = [],
    events = []
  page.on('request', (req) => {
    if (req.url() === path) requests.push(req.method())
  })
  page.on('websocket', (socket) => {
    if (new URL(socket.url()).pathname !== '/api/v2/events') return
    socket.on('framereceived', ({ payload }) => {
      const value = JSON.parse(payload)
      if (value.type === 'mutes.changed') events.push(value)
    })
  })
  await page.goto(origin)
  const [initial, session] = await Promise.all([waitFor(page), login(page, 'admin', password, activate)])
  assert.equal(initial.status(), 200)
  const device = session.deviceId
  assert.ok(device && (await initial.request().headerValue('x-rc-device')) === device)
  // An older client's request, through its own authenticated browser and device.
  const put = (body) =>
    page.evaluate(
      async ({ device, path, body }) => {
        const response = await fetch(path, {
          method: 'PUT',
          headers: { 'Content-Type': 'application/json', 'X-RC-Device': device },
          redirect: 'error',
          body: JSON.stringify(body),
        })
        return { status: response.status, value: response.ok ? await response.json() : null }
      },
      { device, path, body },
    )
  return { page, device, initial: await initial.json(), requests, events, put }
}

// All successful and conflicting HTTP replies here come from the actual server.
async function defer(replies, method, use) {
  assert.equal(replies.handler, null)
  const held = Promise.withResolvers()
  const release = Promise.withResolvers()
  let intercepted = false
  const sent = Promise.withResolvers()
  const handle = async (route) => {
    if (intercepted || route.request().method() !== method) return route.fallback()
    intercepted = true
    const response = await route
      .fetch({ maxRetries: 0, maxRedirects: 0, timeout: 9000 })
      .catch((e) => held.reject(e))
    if (!response) {
      sent.resolve(false)
      return route.abort()
    }
    held.resolve(response)
    try {
      if (await release.promise) await route.abort('failed')
      else await route.fulfill({ response })
      sent.resolve(true)
    } catch {
      sent.resolve(false)
    }
  }
  replies.handler = handle
  const timeout = setTimeout(() => held.reject(new Error('No held appearance reply')), 12500)
  try {
    await use(held.promise, () => release.resolve(true))
  } finally {
    clearTimeout(timeout)
    release.resolve(false)
    const delivered = !intercepted || (await sent.promise)
    replies.handler = null
    assert.ok(delivered)
  }
}

async function exercise(peer, page, writes, activate, touch) {
  const self = await setup(page, activate)
  // An E08 or a dropped PUT can start the next GET while the first response is
  // being released. Removing the page route then competes with the context guard.
  const replies = { handler: null }
  await page.route(path, (route) => (replies.handler ? replies.handler(route) : route.fallback()))
  assert.notEqual(peer.device, self.device)
  assert.deepEqual(peer.initial, self.initial)
  const rail = button(page, '系统设置')
  const drawer = button(page, '展开导航侧栏')
  const panel = page.getByRole('dialog', { name: '系统设置', exact: true })
  const action = (name) => button(panel, name)
  const tab = (name) => panel.getByRole('tab', { name, exact: true })
  const control = (i) => panel.getByRole('switch', { name: names[i], exact: true })
  const swipe = panel.getByRole('combobox', { name: '手机会话左滑' })
  const save = action('保存设置')
  const saved = panel.getByRole('status').filter({ hasText: '已保存' })
  const refused = panel.getByRole('alert').filter({ hasText: '个人设置未确认保存' })
  const stale = panel.getByRole('alert').filter({ hasText: '其他设备已修改设置' })
  const hidden = () => panel.waitFor({ state: 'detached' })
  const close = async () => {
    await activate(action('关闭设置'))
    await hidden()
  }
  const begin = async () => {
    if (touch) await activate(drawer)
    await activate(rail)
  }
  async function open() {
    const [read] = await Promise.all([waitFor(page), begin()])
    await tab('外观').waitFor()
    assert.ok(read.ok() && (await read.request().headerValue('x-rc-device')) === self.device)
    await activate(tab('交互'))
    return read.json()
  }
  const initialCount = self.requests.length
  const opening = waitFor(page)
  await defer(replies, 'GET', async (pending) => {
    await page.evaluate(() => window.dispatchEvent(new Event('focus')))
    const read = await pending
    await begin()
    await panel.getByText('正在读取设置…', { exact: true }).waitFor()
    check(
      'W24-013',
      read.ok() && !(await save.count()) && !(await panel.getByRole('tab').count()),
      '真实 H015 应答延迟时仅显示读取状态，未开放旧偏好编辑',
    )
  })
  await tab('外观').waitFor()
  const first = await (await opening).json()
  check('W24-137', same(first, self.initial), '编辑前模拟窗口重新获得焦点，H015 重核同一账号偏好')
  check(
    'W24-139',
    same(self.requests.slice(initialCount), ['GET']),
    '编辑器打开时共用仍在途的偏好读取，没有额外 H015',
  )
  check(
    touch ? 'W24-002' : 'W24-001',
    same(first, self.initial) &&
      (await tab('外观').getAttribute('aria-selected')) === 'true' &&
      !(await page.locator('.rail-drawer:visible').count()),
    '打开系统设置重核当前账号修订并落在外观，导航抽屉已收回',
  )
  if (!touch) {
    const theme = page.getByLabel('界面模式', { exact: true })
    assert.ok(await theme.isDisabled())
    await activate(tab('交互'))
    await swipe.selectOption('menu')
    await activate(rail)
    await hidden()
    check('W24-010', await theme.isEnabled(), '编辑期间锁住侧栏界面模式，退出恢复可用')
    assert.deepEqual(await open(), first)
    check(
      'W24-003',
      (await swipe.inputValue()) === 'plan' && !self.requests.includes('PUT'),
      '侧栏再次点击关闭，重开没有沿用未提交的菜单草稿',
    )
    await page.locator('.settings-panel').click({ position: { x: 3, y: 3 } })
    await hidden()
    check('W24-018', !self.requests.includes('PUT'), '同一遮罩按下并释放，关闭面板且无提交')
    assert.deepEqual(await open(), first)
  } else {
    await activate(tab('交互'))
  }
  await activate(tab('更新'))
  check(
    'W24-099',
    !(await save.isVisible()) && !(await action('恢复默认').isVisible()),
    '切至更新时不提供个人设置提交区',
  )
  await activate(tab('交互'))
  let current = first
  const checkWrite = async (response, swipe, buttons) => {
    const req = response.request()
    assert.equal(await req.headerValue('x-rc-device'), self.device)
    assert.equal(response.status(), full ? 200 : 422)
    const body = req.postDataJSON()
    assert.equal(body.revision, current.revision)
    assert.ok(layoutKeys.every((key) => Object.hasOwn(body.settings, key)))
    assert.ok(!['railPinned', 'width', 'sessionSort'].some((key) => Object.hasOwn(body.settings, key)))
    assert.equal(body.settings.chatSwipeLeft, swipe)
    assert.deepEqual(body.settings.chatButtons, buttons)
    if (full) {
      current = await response.json()
      assert.deepEqual(current, {
        revision: body.revision + 1,
        settings: { popupExceptions: [], ...body.settings },
      })
    }
    return body.settings
  }
  let count = 0
  async function submit(target, buttons, hold = false) {
    const before = self.requests.length
    const reply = waitFor(page, 'PUT')
    const peerRead = full ? waitFor(peer.page) : null
    if (hold) {
      await defer(replies, 'PUT', async (pending) => {
        await activate(save)
        const sent = await pending
        assert.equal(sent.status(), full ? 200 : 422)
        await save.evaluate((el) => el.click())
        check(
          'W24-100',
          (await save.isDisabled()) && self.requests.slice(before).join() === 'PUT',
          '扣住真实应答期间重复点击禁用按钮，只有一条 H016',
        )
      })
    } else await activate(save)
    count++
    const settings = await checkWrite(await reply, target, buttons)
    await (full ? saved : refused).waitFor()
    await tick(page)
    if (full) {
      const read = await peerRead
      assert.equal(await read.request().headerValue('x-rc-device'), peer.device)
      assert.deepEqual(await read.json(), current)
      assert.deepEqual(peer.events.at(-1), frame(current.revision))
      assert.deepEqual(self.requests.slice(before), ['PUT'])
      assert.equal(await refused.count(), 0)
    } else {
      assert.deepEqual(self.requests.slice(before), ['PUT', 'GET'])
      assert.equal(await saved.count(), 0)
    }
    return settings
  }
  await swipe.selectOption('menu')
  const submitted = await submit('menu', defaults, true)
  check(
    'W24-789',
    submitted.chatSwipeLeft === 'menu' &&
      (full ? current.settings.chatSwipeLeft === 'menu' : same(first, current)),
    full
      ? '左滑改为菜单，完整保存后另一设备收到了相同设置。此处不操作聊天。'
      : 'H016 含 menu 被拒绝，单次回读，没有成功提示',
  )
  check(
    'W24-098',
    layoutKeys.every((key) => Object.hasOwn(submitted, key)) &&
      submitted.sessionMenuOrder.length === 12 &&
      submitted.sessionMenuActions.length === 4,
    full ? '面板旧修订提交完整五字段与两组会话菜单，H016 确认新修订' : '五字段原样发送，Rust 422，未降级重试',
  )
  if (full)
    check(
      'W22-013',
      same(peer.events, [frame(current.revision)]) && !peer.requests.includes('PUT'),
      '本人另一设备只收到版本 2、正整数修订的 E08，通过 H015 读到相同布局',
    )
  else
    check(
      'W24-105',
      (await refused.isVisible()) && !(await saved.count()) && !peer.events.length,
      'Rust 422 后明确提示未确认，无 E08 与已保存',
    )
  const focused = await save.evaluate((el) => document.activeElement === el)
  await page.keyboard.press('Escape')
  await hidden()
  check(
    touch ? 'W24-768' : 'W24-767',
    focused && self.requests.filter((m) => m === 'PUT').length === 1,
    full
      ? '保存后焦点恢复至保存按钮，首次 Esc 关闭，无额外写入'
      : '拒绝后焦点恢复，首次 Esc 关闭，无额外写入。成功路径受 H016 阻塞',
  )
  check(touch ? 'W24-017' : 'W24-016', !(await panel.count()), '键盘直接退出系统设置')
  assert.deepEqual(await open(), current)
  assert.equal(await swipe.inputValue(), full ? 'menu' : 'plan')
  if (!full) {
    check(
      'W24-791.blocked',
      !(await control(1).count()) && submitted.chatButtons.includes('terminal'),
      '独立终端关闭，控件不可见，提交未丢失其偏好',
    )
    for (const i of [0, 2]) {
      await activate(control(i))
      const buttons = defaults.filter((button) => button !== defaults[i])
      const attempted = await submit('plan', buttons)
      check(
        i === 0 ? 'W24-790' : 'W24-792',
        same(attempted.chatButtons, buttons) && (await refused.isVisible()),
        '仅切换该按钮，真实 H016 拒绝并只回读一次，没有成功提示',
      )
      await close()
      assert.deepEqual(await open(), first)
    }
    await close()
    check(
      'W24-105.readback',
      same(await open(), first) && !peer.events.length,
      '显式重开再次确认服务端未写入，无跨设备通知',
    )
    await close()
    assert.equal(count, 3)
    assert.equal(self.requests.filter((method) => method === 'PUT').length, count)
    return
  }
  let expected = [...defaults]
  for (const [i, id] of [
    [0, 'W24-790'],
    [1, 'W24-791'],
    [2, 'W24-792'],
  ]) {
    await activate(control(i))
    expected = expected.filter((key) => key !== defaults[i])
    const changed = await submit('menu', expected)
    check(
      id,
      !(await control(i).isChecked()) &&
        same(changed.chatButtons, expected) &&
        same(current.settings.chatButtons, expected),
      names[i] + ' 单项关闭，其他选择保留，并由独立设备确认。未启动会话或终端',
    )
    if (i === 1) {
      await activate(control(2))
      check('W24-103', !(await saved.count()), '已获确认后再编辑立即撤销成功提示')
      await activate(control(2))
    }
  }
  await close()
  assert.deepEqual(await open(), current)
  const visible = await Promise.all(names.map((_, i) => control(i).isChecked()))
  check(
    'W24-793.empty',
    same(current.settings.chatButtons, []) && visible.every((v) => !v),
    '关闭三项后 H015 与重开面板均保持显式空列表',
  )
  await close()
  // Change an unrelated field and all five layout fields through a second device,
  // then issue the old format with all five omitted. Do not change the app's payload.
  const changed = {
    ...current.settings,
    chatWidth: 61,
    planStageOrder: 'unfinished',
    sessionMenuActions: ['children', 'plan'],
    sessionMenuOrder: [...current.settings.sessionMenuOrder].reverse(),
  }
  const remote = waitFor(page)
  const altered = await peer.put({ revision: current.revision, settings: changed })
  assert.equal(altered.status, 200)
  current = altered.value
  assert.deepEqual(await (await remote).json(), current)
  check(
    'W24-140',
    same(self.events.at(-1), frame(current.revision)) && current.settings.planStageOrder === 'unfinished',
    '另一设备修改阶段顺序和菜单触发重核，此空目录不验证新旧提醒放行',
  )
  const legacy = { ...changed, chatWidth: 62 }
  for (const key of layoutKeys) delete legacy[key]
  const old = await peer.put({ revision: current.revision, settings: legacy })
  assert.equal(old.status, 200)
  current = old.value
  assert.deepEqual(await open(), current)
  check(
    'W24-788',
    current.settings.chatWidth === 62 &&
      current.settings.planStageOrder === 'unfinished' &&
      same(current.settings.sessionMenuOrder, changed.sessionMenuOrder) &&
      same(current.settings.sessionMenuActions, changed.sessionMenuActions),
    '省略布局的旧客户端只改变正文宽度，H015 保留阶段顺序与会话菜单',
  )
  check(
    'W24-794',
    current.settings.chatSwipeLeft === 'menu' &&
      same(current.settings.chatButtons, []) &&
      (await swipe.inputValue()) === 'menu',
    '同一旧请求未覆盖菜单左滑与显式空列表',
  )
  await activate(action('恢复默认'))
  const reset = await submit('plan', defaults)
  const menus = [
    'pin',
    'rename',
    'mute',
    'copyId',
    'search',
    'details',
    'plan',
    'goal',
    'children',
    'copyResume',
    'unarchive',
    'delete',
  ]
  check(
    'W24-097',
    reset.chatWidth === 90 &&
      reset.theme === 'dark' &&
      reset.statusFields.length === 9 &&
      reset.mutedSessions.length === 0 &&
      same(reset.sessionMenuActions, ['plan', 'goal', 'children', 'copyResume']) &&
      same(reset.sessionMenuOrder, menus) &&
      reset.planStageOrder === 'unfinished' &&
      reset.chatSwipeLeft === 'plan',
    '重置账号默认，保留已有阶段顺序，未发送设备布局字段',
  )
  check(
    'W24-793.reset',
    same(current.settings.chatButtons, defaults) &&
      (await Promise.all(names.map((_, i) => control(i).isChecked()))).every(Boolean),
    '恢复默认后重新保存，三项均开启',
  )
  // A non-layout change does not emit E08. The old editor must get a real 409.
  const newer = await peer.put({
    revision: current.revision,
    settings: { ...current.settings, chatWidth: 65 },
  })
  assert.equal(newer.status, 200)
  const before = self.requests.length
  const [conflict, read] = await Promise.all([waitFor(page, 'PUT'), waitFor(page), activate(save)])
  count++
  await stale.waitFor()
  check(
    'W24-104',
    conflict.status() === 409 &&
      conflict.request().postDataJSON().revision === current.revision &&
      same(await read.json(), newer.value) &&
      same(self.requests.slice(before), ['PUT', 'GET']) &&
      !(await saved.count()),
    '另一设备更新后真实 409，只回读最新修订一次，提示重开且无成功提示',
  )
  current = newer.value
  await close()
  assert.deepEqual(await open(), current)
  // Two genuine E08 events while the first response is on its way.
  const reads = self.requests.length
  await page.evaluate(() => {
    const original = Storage.prototype.setItem
    window.buttonCounts = []
    Storage.prototype.setItem = function (key, data) {
      if (key.startsWith('codex-rc.workspace.appearance.v1:'))
        window.buttonCounts.push(JSON.parse(data).chatButtons.length)
      return original.call(this, key, data)
    }
    window.endCapture = () => {
      Storage.prototype.setItem = original
      return window.buttonCounts
    }
  })
  let firstRevision
  await defer(replies, 'GET', async (pending) => {
    const prior = await peer.put({
      revision: current.revision,
      settings: { ...current.settings, chatButtons: [] },
    })
    assert.equal(prior.status, 200)
    const delayed = await pending
    assert.deepEqual(await delayed.json(), prior.value)
    firstRevision = prior.value.revision
    const next = await peer.put({
      revision: firstRevision,
      settings: { ...prior.value.settings, chatButtons: ['plan'] },
    })
    assert.equal(next.status, 200)
    current = next.value
    await until(() => same(self.events.at(-1), frame(current.revision)), page)
    assert.equal(self.requests.length, reads + 1)
  })
  await until(() => self.requests.length === reads + 2, page)
  await page.waitForFunction(() => {
    const key = Object.keys(localStorage).find((k) => k.startsWith('codex-rc.workspace.appearance.v1:'))
    return JSON.parse(localStorage.getItem(key)).chatButtons.join() === 'plan'
  })
  check(
    'W24-143',
    same(self.events.slice(-2), [frame(firstRevision), frame(current.revision)]) &&
      same(self.requests.slice(reads), ['GET', 'GET']) &&
      same(await page.evaluate(() => window.endCapture()), [1]),
    '旧 H015 在途时收到更高 E08，仅补读一次并应用最后的按钮集合',
  )
  const priorWrites = self.requests.length
  await activate(save)
  await stale.waitFor()
  check(
    'W24-148',
    self.requests.length === priorWrites && !(await saved.count()),
    '旧面板本地拒绝覆盖已应用的新修订，无 H016',
  )
  await close()
  assert.deepEqual(await open(), current)
  await activate(action('恢复默认'))
  // Deliver exactly once to the real server. Only the successful response is lost.
  const start = self.requests.length
  const recovered = waitFor(page)
  const peerRead = waitFor(peer.page)
  await defer(replies, 'PUT', async (pending, drop) => {
    await activate(save)
    count++
    const ack = await pending
    assert.equal(ack.status(), 200)
    current = await ack.json()
    assert.deepEqual(await (await peerRead).json(), current)
    drop()
  })
  await refused.waitFor()
  await tick(page)
  check(
    'W24-105',
    same(await (await recovered).json(), current) &&
      same(self.requests.slice(start), ['PUT', 'GET']) &&
      !(await saved.count()),
    '后端已保存且另一设备已读回，只丢弃浏览器回包。未报成功，只回读一次，不重放写入',
  )
  check(
    'W24-142',
    same(self.events.at(-1), frame(current.revision)) && self.requests.length === start + 2,
    '自己的 E08 在丢失回包前到达，与恢复回读合并，未再次读取',
  )
  await close()
  assert.deepEqual(await open(), current)
  await close()
  check(
    touch ? 'W24-015' : 'W24-014',
    !(await panel.count()) && (!touch || (await drawer.evaluate((el) => document.activeElement === el))),
    '关闭按钮退出设置，手机列表焦点回到导航入口',
  )
  const foreground = waitFor(page)
  await page.evaluate(() => document.dispatchEvent(new Event('visibilitychange')))
  check('W24-136', same(await (await foreground).json(), current), '可见页触发恢复可见事件后复查已确认设置')
  assert.deepEqual(await open(), current)
  await swipe.selectOption('menu')
  const changedDuringSave = waitFor(page, 'PUT')
  const intermediate = waitFor(peer.page)
  await defer(replies, 'PUT', async (pending) => {
    await activate(save)
    await pending
    await swipe.selectOption('plan')
  })
  count++
  await checkWrite(await changedDuringSave, 'menu', defaults)
  assert.deepEqual(await (await intermediate).json(), current)
  await page.waitForFunction(() => !document.querySelector('.appearance-actions .primary')?.disabled)
  check(
    'W24-102',
    (await swipe.inputValue()) === 'plan' && !(await saved.count()),
    '真实请求提交后再次编辑，不把旧应答标记成新草稿已保存',
  )
  await submit('plan', defaults)
  const shown = Date.now()
  await saved.waitFor({ state: 'detached' })
  check(
    'W24-101',
    Date.now() - shown > 1700 && (await save.isEnabled()),
    '保存结果经状态区宣读后定时消失，不影响后续提交',
  )
  await close()
  assert.equal(self.requests.filter((method) => method === 'PUT').length, count)
  assert.ok(writes.every((url) => url === api + 'auth/login' || url === path))
}

async function until(done, page) {
  const start = Date.now()
  while (!done()) {
    assert.ok(Date.now() - start < 7000)
    await tick(page)
  }
}

await pair(async () => {
  await fixture(false, async (page, _, activate) => {
    // Only change isolated browser storage while H015 has no account preferences.
    for (const value of ['forward', 'unfinished', 'reverse', 'invalid', null]) {
      const read = waitFor(page)
      if (value === 'forward') {
        await page.goto(origin)
        await page.evaluate(
          (value) =>
            localStorage.setItem('codex-rc.appearance.v1', JSON.stringify({ planStageOrder: value })),
          value,
        )
        await login(page, 'admin', password, activate)
      } else {
        await page.evaluate((value) => {
          const key = Object.keys(localStorage).find((k) => k.startsWith('codex-rc.workspace.appearance.v1:'))
          localStorage.setItem(key, JSON.stringify(value ? { planStageOrder: value } : {}))
        }, value)
        await page.reload()
      }
      const remote = await (await read).json()
      const restored = await page.evaluate(() => {
        const key = Object.keys(localStorage).find((k) => k.startsWith('codex-rc.workspace.appearance.v1:'))
        return JSON.parse(localStorage.getItem(key)).planStageOrder
      })
      check(
        'W24-787.' + (value || 'missing'),
        remote.revision === 0 &&
          remote.settings === null &&
          restored === (['forward', 'unfinished'].includes(value) ? value : 'reverse'),
        '仅写入隔离设备的本机缓存，服务器尚无设置。加载 ' + (value || '缺省') + ' 后得到 ' + restored,
      )
    }
  })
  if (full)
    await fixture(
      false,
      async (page, _, activate) => {
        const old = await setup(page, activate)
        const saved = await old.put({
          revision: 0,
          settings: {
            theme: 'system',
            chatWidth: 90,
            statusFields: ['model'],
            renderAllMessages: false,
            autoInteractionPopup: true,
            terminalPasteEnter: true,
            confirmSystemPaste: true,
          },
        })
        check(
          'W24-794.initial',
          saved.status === 200 &&
            saved.value.settings.planStageOrder === 'reverse' &&
            saved.value.settings.chatSwipeLeft === 'plan' &&
            same(saved.value.settings.chatButtons, defaults),
          '无历史偏好时旧客户端首次保存，主线补入默认阶段顺序、左滑目标和三个快捷入口',
        )
      },
      permit,
    )
  for (const touch of [false, true]) {
    await fixture(
      !touch,
      async (page, _, activate) => {
        const peer = await setup(page, activate)
        await fixture(
          touch,
          (page, writes, activate) => exercise(peer, page, writes, activate, touch),
          permit,
        )
      },
      permit,
    )
  }
})
