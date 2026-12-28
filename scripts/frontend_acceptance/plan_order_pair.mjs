// Two disposable browser identities share one synthetic account and target.
// Only the paired service may supply plan details, preferences and events.
import assert from 'node:assert/strict'
import { isDeepStrictEqual as same } from 'node:util'
import { api, button, check, fixture, login, mode, origin, pair, password } from './registry_fixture.mjs'
import { readerAccess } from './reader_fixture.mjs'
import { swipe } from '../../frontend/tests/workspace/touch.mjs'
import { commonSessionActions } from '../../frontend/tests/session-inspection.mjs'
import { sessionFilter } from '../../frontend/tests/session-filter.mjs'
const path = api + 'appearance',
  python = mode === 'python'
const read = (page, method = 'GET') =>
  page.waitForResponse((r) => r.url() === path && r.request().method() === method)
const role = (page, name) => page.getByRole('dialog', { name, exact: true })
const hidden = (el) => el.waitFor({ state: 'detached' })
const eventLoop = (page) =>
  page.evaluate(() => new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(done))))
const draft = 'fixture only unsent'
async function device(touch, run, menuPreference = false) {
  const { select, permit } = readerAccess()
  await fixture(
    touch,
    async (page, writes, activate) => {
      const events = [],
        selections = [],
        details = []
      page.on('websocket', (socket) => {
        socket.on('framereceived', ({ payload }) => {
          const event = JSON.parse(payload)
          if (event.type === 'mutes.changed') events.push(event)
        })
        socket.on('framesent', ({ payload }) => {
          const event = JSON.parse(payload)
          if (event.type === 'transcript.subscribe') selections.push(event.subscription)
        })
      })
      page.on('request', (request) => {
        const url = new URL(request.url())
        if (url.pathname.endsWith('/details')) details.push(url.searchParams.get('section'))
      })
      await page.goto(origin)
      if (menuPreference)
        await page.evaluate(() =>
          localStorage.setItem('codex-rc.appearance.v1', JSON.stringify({ chatSwipeLeft: 'menu' })),
        )
      const targets = page.waitForResponse(api + 'targets')
      const initial = read(page)
      const { deviceId } = await login(page, 'admin', password, activate)
      const target = (await (await targets).json()).items[0]
      const row = page
        .locator('.thread-entry')
        .filter({ has: page.getByText('alpha current', { exact: true }) })
      await row.waitFor()
      const endpoint = select(
        api + 'targets/' + encodeURIComponent(target.id),
        await row.getAttribute('data-thread-id'),
      )
      await activate(row.locator('.thread-row'))
      const transcript = page.locator('.chat .transcript')
      await transcript.getByText('alpha paired message', { exact: true }).waitFor()
      const input = page.getByLabel('会话消息输入', { exact: true })
      await input.fill(draft)
      const header = page.locator('.chat-header')
      const menu = role(page, '会话管理')
      const plan = role(page, '工作计划')
      const order = plan.getByRole('combobox', { name: '计划阶段顺序' })
      const toggle = button(header, '工作计划')
      const readPlan = () =>
        page.waitForResponse(
          (r) =>
            r.url().startsWith(endpoint + '/details?') &&
            new URL(r.url()).searchParams.get('section') === 'plan',
        )
      const settled = () => hidden(page.locator('.workspace[data-swipe]'))
      const open = async (bySwipe) => {
        const [response] = await Promise.all([
          readPlan(),
          bySwipe ? swipe(transcript, 270, -215) : activate(toggle),
        ])
        await settled()
        await plan.waitFor()
        assert.equal(response.request().method(), 'GET')
        assert.equal(response.status(), 200)
        const body = await response.json()
        assert.equal(body.targetId, target.id)
        if (python) {
          check(
            'FE2.plan.current',
            body.plan?.steps?.map((s) => s.step).join() ===
              'current 1,current 2,current 3,current 4,current 5',
            '真实计划分区包含五个本轮阶段',
          )
          check(
            'FE2.plan.previous',
            body.lastPlan?.steps?.map((s) => s.step).join() ===
              'earlier 1,earlier 2,earlier 3,earlier 4,earlier 5',
            '真实计划分区包含五个上轮阶段',
          )
          await order.waitFor()
        } else {
          await eventLoop(page)
          check(
            'H065.plan.blocked',
            body.plan === null && body.lastPlan === null && !(await order.count()),
            'Rust 详情未提供计划内容，无阶段排序入口，不计写入与跨端成功',
          )
        }
        return body
      }
      const close = async () => {
        if (touch) await swipe(plan.locator('.dialog-body'), 65, 200)
        else await activate(button(plan, '关闭工作计划'))
        await hidden(plan)
        await settled()
      }
      assert.equal((await initial).status(), 200)
      await run({
        page,
        input,
        header,
        transcript,
        events,
        selections,
        details,
        deviceId,
        plan,
        order,
        menu,
        open,
        close,
        toggle,
        settled,
        writes,
      })
      assert.ok(
        writes.every(
          (url) =>
            url === api + 'auth/login' ||
            (python && url === path) ||
            url === api + 'targets/' + encodeURIComponent(target.id) + '/preferences' ||
            url.startsWith(endpoint + '/reading?'),
        ),
      )
    },
    (request) => permit(request) || (python && request.method() === 'PUT' && request.url() === path),
  )
}
async function sync(from, to, act) {
  const count = from.writes.filter((url) => url === path).length
  const [updated, received] = await Promise.all([read(from.page, 'PUT'), read(to.page), act()])
  const body = updated.request().postDataJSON()
  const value = await updated.json()
  assert.equal(await updated.request().headerValue('x-rc-device'), from.deviceId)
  assert.equal(await received.request().headerValue('x-rc-device'), to.deviceId)
  assert.equal(updated.status(), 200)
  assert.equal(received.status(), 200)
  assert.deepEqual(value, await received.json())
  assert.equal(value.revision, body.revision + 1)
  assert.equal(from.writes.filter((url) => url === path).length, count + 1)
  await eventLoop(to.page)
  assert.deepEqual(to.events.at(-1), { type: 'mutes.changed', schemaVersion: 2, revision: value.revision })
  return value.settings
}

async function sorted({ plan, order }, choice, indices) {
  assert.equal(await order.inputValue(), choice)
  for (const [label, key] of [
    ['本轮阶段', 'current'],
    ['上次阶段', 'earlier'],
  ]) {
    const rows = plan.locator('ol[aria-label="' + label + '"] li')
    const visible = await rows.evaluateAll((nodes) =>
      nodes.map((node) => [
        node.value,
        node.querySelector('.task-text').textContent,
        node.getAttribute('aria-current'),
      ]),
    )
    assert.deepEqual(
      visible,
      indices.map((i) => [i, key + ' ' + i, key === 'current' && i === 3 ? 'step' : null]),
    )
  }
}
async function sortPlans(phone, peer) {
  assert.notEqual(phone.deviceId, peer.deviceId)
  const subscriptions = [...peer.selections]
  assert.ok(subscriptions.length)
  for (const [id, choice, indices] of [
    ['W24-785', 'forward', [1, 2, 3, 4, 5]],
    ['W24-786', 'unfinished', [3, 2, 5, 1, 4]],
    ['W24-784', 'reverse', [5, 4, 3, 2, 1]],
  ]) {
    const saved = await sync(phone, peer, () => phone.order.selectOption(choice))
    await sorted(phone, choice, indices)
    await sorted(peer, choice, indices)
    check(
      id,
      saved.planStageOrder === choice && same(phone.details, ['plan']),
      '手机提交 ' + choice + '，H016 确认，两组阶段按原下标与文字排列，进行中标记仍在原阶段三',
    )
    check(
      'W22-224',
      same(peer.selections, subscriptions) &&
        same(peer.details, ['plan']) &&
        (await peer.input.inputValue()) === draft,
      '桌面设备 E08 修订到达后 H015 读回 ' + choice + '，两组排序一致，订阅、草稿与计划读取次数不变',
    )
  }
}
async function swipePlan(phone) {
  const { transcript, details, input } = phone
  const top = () => transcript.evaluate((el) => el.scrollTop)
  const before = await top()
  const count = details.length
  await phone.open(true)
  await phone.close()
  check(
    'W07-428',
    same(details.slice(count), ['plan']) && (await top()) === before && (await input.inputValue()) === draft,
    '正文左滑只请求计划分区，右滑原路返回，短消息阅读位置与输入草稿不变',
  )
}

// Finish a real preview with the same pointer. A second contact must discard it.
async function release(target, kind = 'touchend') {
  return target.evaluate((node, type) => {
    const event = new Event(type, { bubbles: true, cancelable: true })
    const finger = { identifier: 7, clientX: 90, clientY: 200 }
    Object.defineProperties(event, {
      touches: { value: type === 'touchmove' ? [finger, { identifier: 8, clientX: 120, clientY: 200 }] : [] },
      changedTouches: { value: [finger] },
    })
    node.dispatchEvent(event)
    return node.closest('.workspace')?.style.getPropertyValue('--slide-time')
  }, kind)
}
const hold = (target) => swipe(target, 270, -180, 0, 'hold')
async function menuGestures(phone) {
  const { page, header, input, menu, transcript, plan, details, settled } = phone
  const layers = page.locator('.session-layers')
  const preview = layers.locator('.session-menu-dialog')
  const count = details.length
  const intact = async () =>
    (await input.inputValue()) === draft &&
    (await header.locator('h2').innerText()) === 'alpha current' &&
    details.length === count &&
    !(await plan.count())
  async function reset(type) {
    await hold(header)
    await preview.waitFor()
    const time = await release(header, type)
    await settled()
    await hidden(layers)
    return time
  }
  check(
    'W07-044',
    (await reset('touchcancel')) === '160ms' && (await intact()),
    '明确触发 touchcancel，回弹时长为 160ms，移除预览，保留聊天与草稿',
  )
  check(
    'W07-092',
    (await reset('touchmove')) === '160ms' && (await intact()),
    '菜单预览中增加第二触点，预览复位，无会话切换或计划读取',
  )
  for (const [id, target] of [
    ['W07-039', transcript],
    ['W07-040', header],
  ]) {
    await hold(target)
    const snapshot = await preview.elementHandle()
    const bounds = await preview.boundingBox()
    assert.ok(Math.abs(bounds.width - page.viewportSize().width) < 1)
    assert.ok(Math.abs(bounds.x - bounds.width + 90) < 2)
    const inert = await layers.evaluate((el) => {
      const button = el.querySelector('button:not(:disabled)')
      if (!button) return false
      button.focus()
      return el.inert && el.getAttribute('aria-hidden') === 'true' && !el.contains(document.activeElement)
    })
    assert.equal(await menu.count(), 0)
    await release(target)
    await settled()
    await menu.getByRole('heading', { name: 'alpha current', exact: true }).waitFor()
    const active = await layers.evaluate((el) => {
      const button = el.querySelector('button:not(:disabled)')
      button?.focus()
      return !el.inert && button === document.activeElement
    })
    check(
      'W07-091',
      inert && active && !(await snapshot.evaluate((el) => el.isConnected)),
      '预览 inert、aria-hidden 且按钮无法聚焦，提交后旧菜单已释放，新菜单按钮可聚焦',
    )
    assert.ok(await intact())
    await swipe(menu, 90, 170)
    await hidden(menu)
    await settled()
    check(
      id,
      await intact(),
      '左滑预览按全宽偏移 90px，松手显示同一会话的菜单，右滑后标题、草稿不变，未读取计划',
    )
  }
}
async function controls(phone, peer) {
  const { header, page, input, toggle, settled } = phone
  const panel = role(peer.page, '系统设置')
  const left = panel.getByRole('combobox', { name: '手机会话左滑' })
  const option = (name) => panel.getByRole('switch', { name, exact: true })
  const mode = page.locator('.composer-status').getByRole('checkbox', { name: 'Plan 模式', exact: true })
  const save = () => sync(peer, phone, () => button(panel, '保存设置').click())
  await Promise.all([read(peer.page), button(peer.page, '系统设置').click()])
  await panel.getByRole('tab', { name: '交互', exact: true }).click()
  assert.ok(await toggle.isVisible())
  await option('工作计划按钮').click()
  assert.deepEqual((await save()).chatButtons, ['terminal', 'planMode'])
  await hidden(toggle)
  check(
    'W24-790',
    (await mode.isVisible()) && (await input.inputValue()) === draft,
    '只移除工作计划按钮后会话标题入口隐藏，草稿和模式入口保留',
  )
  await swipePlan(phone)
  const before = await mode.isChecked()
  await option('Plan 模式开关').click()
  assert.deepEqual((await save()).chatButtons, ['terminal'])
  await hidden(mode)
  check(
    'W24-792',
    (await input.inputValue()) === draft && !(await toggle.count()),
    '只移除 Plan 模式开关，保留草稿，未发起模式修改',
  )
  await button(header, '当前会话更多操作').tap()
  await button(commonSessionActions(phone.menu), '工作计划').tap()
  await phone.order.waitFor()
  check(
    'W24-790.menu',
    !(await toggle.count()) && (await phone.plan.isVisible()),
    '隐藏标题的计划按钮后，菜单仍能进入相同的工作计划',
  )
  await button(phone.plan, '关闭工作计划').tap()
  await hidden(phone.plan)
  if (await phone.menu.isVisible()) await button(phone.menu, '关闭会话管理').tap()
  await hidden(phone.menu)
  await hold(header)
  const layers = page.locator('.session-layers')
  await layers.locator('.plan-window').waitFor()
  await left.selectOption('menu')
  assert.equal((await save()).chatSwipeLeft, 'menu')
  await settled()
  await hidden(layers)
  await release(header)
  await eventLoop(page)
  check(
    'W07-045',
    !(await layers.count()) && (await input.inputValue()) === draft,
    '左滑预览中桌面保存新目标，手机 H015 读回后丢弃旧手势，迟到的释放不打开菜单与计划',
  )
  await menuGestures(phone)
  await button(panel, '恢复默认').click()
  assert.equal((await save()).chatSwipeLeft, 'plan')
  await toggle.waitFor()
  await mode.waitFor()
  check(
    'W24-792',
    (await mode.isChecked()) === before && (await input.inputValue()) === draft,
    '恢复后模式状态和输入保持不变',
  )
  await swipePlan(phone)
  check(
    'W24-789',
    (await toggle.isVisible()) && (await left.inputValue()) === 'plan',
    '默认进入计划，保存 menu 后标题和正文均进入菜单，恢复默认再次保存后左滑进入计划',
  )
}
async function archived(phone) {
  const { page, header, plan, menu, details, settled } = phone
  const count = details.length
  await button(page, '返回会话列表').tap()
  const [response] = await Promise.all([
    page.waitForResponse(
      (r) => r.url().includes('/threads?') && new URL(r.url()).searchParams.get('archived') === 'true',
    ),
    sessionFilter(page, 'status').selectOption('archived'),
  ])
  const row = page
    .locator('.thread-entry')
    .filter({ has: page.getByText('archived fixture', { exact: true }) })
  if (!python) {
    const body = await response.json()
    check(
      'W07-429.blocked',
      response.status() === 422 &&
        body.code === 'NOT_IMPLEMENTED' &&
        !(await row.count()) &&
        !(await menu.count()),
      'Rust 归档列表明确拒绝，无法进入归档聊天，不计菜单成功',
    )
    return
  }
  assert.equal(response.status(), 200)
  await row.locator('.thread-row').tap()
  await header.getByText('archived fixture', { exact: true }).waitFor()
  await hold(header)
  const layers = page.locator('.session-layers')
  await layers.locator('.session-menu-dialog').waitFor()
  assert.ok(await layers.evaluate((el) => el.inert))
  assert.equal(await layers.locator('.plan-window').count(), 0)
  await release(header)
  await menu.getByRole('heading', { name: 'archived fixture', exact: true }).waitFor()
  assert.equal(await menu.getByRole('button', { name: /^(工作计划|任务目标|子智能体)$/ }).count(), 0)
  assert.equal(await menu.locator('.terminal-summary').count(), 0)
  await swipe(menu, 90, 170)
  await hidden(menu)
  await settled()
  check(
    'W07-429',
    (await header.locator('h2').innerText()) === 'archived fixture' &&
      !(await plan.count()) &&
      details.length === count,
    '默认左滑在归档会话回退受限菜单，右滑回原会话，不出现计划、任务、子智能体或终端',
  )
}
await pair(async () => {
  await device(false, async (peer) => {
    await peer.open(false)
    await device(true, async (phone) => {
      await phone.open(true)
      if (python) await sortPlans(phone, peer)
      await phone.close()
      await peer.close()
      await swipePlan(phone)
      if (python) await controls(phone, peer)
      await archived(phone)
    })
  })
  if (!python) await device(true, menuGestures, true)
})
