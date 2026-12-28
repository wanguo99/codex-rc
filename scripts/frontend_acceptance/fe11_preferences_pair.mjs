// Compare the H114 and H016 contracts independently. No HTTP response is mocked.
import assert from 'node:assert/strict'
import {
  origin,
  mode,
  api,
  password,
  login,
  narrow,
  button,
  check,
  pair,
  fixture,
} from './registry_fixture.mjs'
const section = process.env.RC_FE11_SECTION
delete process.env.RC_FE11_SECTION
assert.ok(['order', 'appearance'].includes(section))
const rust = mode === 'rust'
const appearance = api + 'appearance'
const order = api + 'session-order'
let allowed
function permit(req) {
  if (!allowed || req.url() !== allowed.url || req.method() !== allowed.method) return false
  const body = req.postDataJSON()
  if (allowed.url === order) {
    const target = body.targets?.[0]
    if (
      body.pinned ||
      body.targets.length !== 1 ||
      target?.targetId !== allowed.target ||
      target.scope !== allowed.scope ||
      target.revision !== allowed.revision ||
      target.connectionEpoch !== allowed.epoch ||
      Object.keys(target.positions).length !== 2 ||
      allowed.ids.some((id, i) => target.positions[id] !== 1 - i)
    )
      return false
  } else if (
    body.revision !== allowed.revision ||
    body.settings.chatSwipeLeft !== 'menu' ||
    JSON.stringify(body.settings.chatButtons) !== '["terminal"]'
  )
    return false
  allowed = undefined
  return true
}
const read = (page, url) =>
  page.waitForResponse((r) => r.url() === url && r.request().method() === 'GET' && r.ok())
async function send(page, expected, action) {
  allowed = expected
  const [response] = await Promise.all([
    page.waitForResponse((r) => r.url() === expected.url && r.request().method() === expected.method),
    action(),
  ])
  assert.equal(allowed, undefined)
  return response
}
async function reorder(page, base, initial) {
  const rows = page.locator('.thread-list .thread-row.row-reorderable')
  const orderIds = () =>
    rows.evaluateAll((els) => els.map((row) => row.closest('.thread-entry').dataset.threadId))
  const ids = await orderIds()
  assert.equal(new Set(ids).size, 2)
  const pref = base + '/preferences'
  const reread = rust ? read(page, pref) : null
  const response = await send(
    page,
    {
      url: order,
      method: 'PATCH',
      target: initial.targetId,
      epoch: initial.epoch,
      scope: initial.scope,
      revision: initial.revision,
      ids,
    },
    () => rows.first().press('ArrowDown'),
  )
  if (rust) {
    const current = await (await reread).json()
    assert.deepEqual(current, initial)
    const notice = page.getByRole('status').filter({ hasText: 'alpha ·' })
    await notice.first().waitFor()
    const explicit = await notice.filter({ hasText: '当前服务不支持保存该偏好' }).first().isVisible()
    check(
      'FE11.H114.gap',
      response.status() === 405 && JSON.stringify(await orderIds()) === JSON.stringify(ids),
      '排序 PATCH 返回 405，界面恢复原顺序，服务端重读与初始状态一致',
    )
    check(
      explicit ? 'FE11.H114.unsupported' : 'FE11.H114.notice.gap',
      await notice.first().isVisible(),
      explicit
        ? '界面明确提示当前服务不支持保存该偏好'
        : '界面有错误提示，未明确说明当前服务不支持保存该偏好',
    )
  } else {
    assert.equal(response.status(), 200)
    const [current] = await response.json()
    assert.deepEqual(current.manualRanks, response.request().postDataJSON().targets[0].positions)
    await page.waitForFunction(
      (id) =>
        document.querySelector('.thread-list .thread-row.row-reorderable').closest('.thread-entry').dataset
          .threadId === id,
      ids[1],
    )
    const reloaded = read(page, pref)
    await page.reload()
    const persisted = await (await reloaded).json()
    check(
      'FE11.H114.saved',
      current.revision === initial.revision + 1 &&
        persisted.revision === current.revision &&
        ids.every((id, i) => persisted.manualRanks[id] === 1 - i),
      '排序 PATCH 返回 200，手动排序已反转，刷新后读取相同修订和顺位',
    )
  }
}
async function settings(page, activate) {
  const panel = page.getByRole('dialog', { name: '系统设置' })
  const open = async () => {
    if (narrow) await activate(button(page, '展开导航侧栏'))
    const [reply] = await Promise.all([read(page, appearance), activate(button(page, '系统设置'))])
    await panel.waitFor()
    await activate(panel.getByRole('tab', { name: '交互', exact: true }))
    return reply.json()
  }
  const initial = await open()
  const swipe = panel.getByRole('combobox', { name: '手机会话左滑' })
  const prior = await swipe.inputValue()
  await swipe.selectOption('menu')
  for (const name of ['工作计划按钮', 'Plan 模式开关'])
    await panel.getByRole('switch', { name, exact: true }).uncheck()
  const response = await send(page, { url: appearance, method: 'PUT', revision: initial.revision }, () =>
    activate(button(panel, '保存设置')),
  )
  const failed = panel.getByRole('alert').filter({ hasText: '个人设置未确认保存' })
  const saved = panel.getByRole('status').filter({ hasText: '已保存' })
  await (rust ? failed : saved).waitFor()
  assert.equal(await (rust ? saved : failed).count(), 0)
  await activate(button(panel, '关闭设置'))
  await panel.waitFor({ state: 'hidden' })
  const persisted = await open()
  if (rust) {
    assert.deepEqual(persisted, initial)
    check(
      'FE11.H016.gap',
      response.status() === 422 && (await swipe.inputValue()) === prior,
      '保存交互设置返回 422，界面提示未确认保存，重开后修订和设置均未改变',
    )
  } else {
    const result = await response.json()
    assert.deepEqual(result, persisted)
    check(
      'FE11.H016.saved',
      response.status() === 200 &&
        persisted.revision === initial.revision + 1 &&
        (await swipe.inputValue()) === 'menu' &&
        JSON.stringify(persisted.settings.chatButtons) === '["terminal"]',
      '保存交互设置返回 200，修订增加一次，重开后设置读回一致',
    )
  }
}
async function run(page, writes, activate) {
  const targets = read(page, api + 'targets')
  const prefs = page.waitForResponse(
    (r) => r.url().endsWith('/preferences') && r.request().method() === 'GET' && r.ok(),
  )
  await page.goto(origin)
  await login(page, 'admin', password, activate)
  const [target] = (await (await targets).json()).items
  const base = api + 'targets/' + encodeURIComponent(target.id)
  const p = await prefs
  assert.equal(p.url(), base + '/preferences')
  await page.locator('.thread-list .row-reorderable').nth(1).waitFor()
  if (section === 'order') await reorder(page, base, await p.json())
  else await settings(page, activate)
  assert.deepEqual(writes, [api + 'auth/login', section === 'order' ? order : appearance])
}
await pair(() => fixture(narrow, run, permit))
