// Each receipt comes from the isolated service. The fixture permits one named write at a time.
import assert from 'node:assert/strict'
import { api, narrow, button, check, pair, fixture } from './registry_fixture.mjs'
import { reader, signal, exact, selectActive } from './plan_fixture.mjs'

const appearance = api + 'appearance'
const all = ['plan', 'terminal', 'planMode']
let allowed
function permit(req) {
  if (reader.permit(req)) return true
  if (!allowed || req.url() !== appearance || req.method() !== 'PUT') return false
  const { revision, settings } = req.postDataJSON()
  if (
    revision !== allowed.revision ||
    settings.chatSwipeLeft !== allowed.swipe ||
    settings.planStageOrder !== allowed.order ||
    JSON.stringify(settings.chatButtons) !== JSON.stringify(allowed.buttons)
  )
    return false
  allowed = undefined
  return true
}
const read = (page) =>
  page.waitForResponse((r) => r.url() === appearance && r.request().method() === 'GET' && r.ok())
async function save(page, current, order, action, swipe = 'plan', buttons = all) {
  allowed = { revision: current.revision, order, swipe, buttons }
  const [response] = await Promise.all([
    page.waitForResponse((r) => r.url() === appearance && r.request().method() === 'PUT'),
    action(),
  ])
  assert.equal(allowed, undefined)
  assert.equal(response.status(), 200)
  const result = await response.json()
  assert.equal(result.revision, current.revision + 1)
  assert.equal(result.settings.planStageOrder, order)
  assert.equal(result.settings.chatSwipeLeft, swipe)
  assert.deepEqual(result.settings.chatButtons, buttons)
  return result
}

async function sort(page, activate, plan, transcript, readPlan, initial) {
  const first = await readPlan('plan', () => signal('earlier'))
  await exact(plan, '当前阶段 3').waitFor()
  const refresh = button(plan, '刷新')
  async function next(step) {
    await signal(step)
    await transcript.getByText(new RegExp(step)).first().waitFor()
    return readPlan('plan', () => activate(refresh))
  }
  const past = await next('next')
  const both = await next('current')
  await exact(plan, '当前阶段 3').waitFor()
  assert.deepEqual(past.lastPlan, first.plan)
  assert.deepEqual(both.lastPlan, first.plan)
  const sections = plan.locator('.plan-steps > details')
  const previous = sections.nth(1)
  if (!(await previous.evaluate((el) => el.open))) await activate(previous.locator(':scope > summary'))
  await previous.locator('ol').waitFor()
  const order = plan.getByLabel('计划阶段顺序', { exact: true })
  const forward = [1, 2, 3, 4, 5]
  const reverse = [...forward].reverse()
  const stages = async (expected) => {
    for (const [i, key, native] of [
      [0, 'current', both.plan],
      [1, 'earlier', both.lastPlan],
    ]) {
      assert.deepEqual(
        native.steps.map((s) => s.step),
        forward.map((n) => key + ' phase ' + n),
      )
      const rows = await sections
        .nth(i)
        .locator('li')
        .evaluateAll((nodes) =>
          nodes.map((li) => [
            li.value,
            li.querySelector('strong').textContent,
            li.querySelector('p').textContent,
            li.getAttribute('aria-current'),
          ]),
        )
      assert.deepEqual(
        rows,
        expected.map((n) => [n, '阶段 ' + n, key + ' phase ' + n, i === 0 && n === 3 ? 'step' : null]),
      )
    }
    assert.ok(await exact(plan, '当前阶段 3').isVisible())
    assert.ok(await exact(plan, '已完成 2 / 5').isVisible())
  }
  assert.equal(await order.inputValue(), 'reverse')
  await stages(reverse)
  let view = initial
  for (const [value, ids, code] of [
    ['forward', forward, 'W24-785'],
    ['unfinished', [3, 2, 5, 1, 4], 'W24-786'],
    ['reverse', reverse, 'W24-784'],
    ['forward', forward, 'FE12.H016.orderAgain'],
  ]) {
    view = await save(page, view, value, () => order.selectOption(value))
    await plan.locator('[aria-label="计划阶段顺序"]:enabled').waitFor()
    await stages(ids)
    check(
      code,
      (await order.inputValue()) === value,
      'H016 修订只增一次，本轮和历史按 ' + value + ' 排列，阶段编号、正文、当前项和完成数保持',
    )
  }
  return view
}

async function run(page, writes, activate) {
  const initial = read(page)
  const { plan, header, transcript, read: readPlan, path } = await selectActive(page, activate)
  const first = await (await initial).json()
  assert.equal(first.settings.planStageOrder, 'reverse')
  await readPlan('plan', () => activate(header))
  const sorted = await sort(page, activate, plan, transcript, readPlan, first)
  await activate(button(plan, '关闭工作计划'))
  await plan.waitFor({ state: 'hidden' })
  if (narrow) await activate(button(page, '返回会话列表'))
  const panel = page.getByRole('dialog', { name: '系统设置' })
  const swipe = panel.getByRole('combobox', { name: '手机会话左滑' })
  const toggles = ['工作计划按钮', 'Plan 模式开关'].map((name) =>
    panel.getByRole('switch', { name, exact: true }),
  )
  async function open() {
    if (narrow) await activate(button(page, '展开导航侧栏'))
    const [reply] = await Promise.all([read(page), activate(button(page, '系统设置'))])
    await panel.waitFor()
    await activate(panel.getByRole('tab', { name: '交互', exact: true }))
    return reply.json()
  }
  const previous = await open()
  assert.deepEqual(previous, sorted)
  assert.equal(await swipe.inputValue(), 'plan')
  for (const t of toggles) assert.ok(await t.isChecked())
  await swipe.selectOption('menu')
  for (const t of toggles) await t.uncheck()
  const saved = await save(page, previous, 'forward', () => activate(button(panel, '保存设置')), 'menu', [
    'terminal',
  ])
  await panel.getByRole('status').filter({ hasText: '已保存' }).waitFor()
  await activate(button(panel, '关闭设置'))
  await panel.waitFor({ state: 'hidden' })
  const persisted = await open()
  assert.deepEqual(persisted, saved)
  check(
    'W24-098',
    persisted.revision === first.revision + 5 && persisted.settings.planStageOrder === 'forward',
    '关闭后重开系统设置，H015 精确读回最后保存的布局，阶段顺序未被覆盖',
  )
  check('W24-789', (await swipe.inputValue()) === 'menu', '方向为菜单，重开选择框仍与回执一致')
  for (const [i, id] of ['W24-790', 'W24-792'].entries())
    check(
      id,
      !(await toggles[i].isChecked()),
      '重开后仍关闭' + ['工作计划按钮', 'Plan 模式开关'][i] + '，回执保留终端按钮',
    )
  check(
    'FE12.H016.writes',
    writes.filter((url) => url === appearance).length === 5 && !writes.includes(path + '/messages'),
    '四次修改阶段顺序，一次保存交互控件，无重复保存或聊天写入',
  )
}
await pair(() => fixture(narrow, run, permit))
