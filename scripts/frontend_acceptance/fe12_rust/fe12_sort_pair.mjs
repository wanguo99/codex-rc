import assert from 'node:assert/strict'
import { narrow, button, check, pair, fixture, api } from './registry_fixture.mjs'
import { reader, signal, exact, selectActive } from './plan_fixture.mjs'
const original = process.env.RC_FE12_STAGE_SORT
delete process.env.RC_FE12_STAGE_SORT
const intended = { forward: 'unfinished', unfinished: 'reverse', reverse: 'forward' }[original]
const steps = { forward: [1, 2, 3, 4, 5], reverse: [5, 4, 3, 2, 1], unfinished: [3, 2, 5, 1, 4] }[original]
let tried
function permit(request) {
  if (reader.permit(request)) return true
  if (tried || request.url() !== api + 'appearance' || request.method() !== 'PUT') return false
  const packet = request.postDataJSON()
  if (packet.revision !== 1 || packet.settings?.planStageOrder !== intended) return false
  tried = packet.settings
  return true
}
async function run(page, writes, activate) {
  const { plan, read, header, path, transcript } = await selectActive(page, activate)
  await read('plan', () => activate(header))
  const refresh = button(plan, '刷新')
  const order = plan.getByLabel('计划阶段顺序', { exact: true })
  const current = plan.locator('ol[aria-label="本轮阶段"]')
  const last = plan.locator('ol[aria-label="上次阶段"]')
  const first = await read('plan', () => signal('earlier'))
  await exact(plan, '当前阶段 3').waitFor()
  const advance = async (step) => {
    await signal(step)
    await transcript.getByText(new RegExp(step)).first().waitFor()
    return read('plan', () => activate(refresh))
  }
  const earlier = await advance('next')
  const both = await advance('current')
  await exact(plan, '当前阶段 3').waitFor()
  assert.deepEqual(earlier.lastPlan, first.plan)
  assert.deepEqual(both.lastPlan, first.plan)
  assert.deepEqual(
    both.plan.steps.map((s) => s.step),
    [1, 2, 3, 4, 5].map((i) => 'current phase ' + i),
  )
  assert.deepEqual(
    both.lastPlan.steps.map((s) => s.step),
    [1, 2, 3, 4, 5].map((i) => 'earlier phase ' + i),
  )
  const reveal = plan.locator('.plan-steps > details').nth(1)
  if (!(await reveal.evaluate((el) => el.open))) await activate(reveal.locator(':scope > summary'))
  await last.waitFor()
  const verify = async () => {
    assert.equal(await order.inputValue(), original)
    for (const [list, active] of [
      [current, true],
      [last, false],
    ]) {
      const data = await list
        .locator('li')
        .evaluateAll((nodes) =>
          nodes.map((li) => [
            li.value,
            li.getAttribute('aria-current'),
            li.querySelector('strong').textContent,
            li.querySelector('p').textContent,
          ]),
        )
      assert.deepEqual(
        data,
        steps.map((i) => [
          i,
          active && i === 3 ? 'step' : null,
          '阶段 ' + i,
          (active ? 'current' : 'earlier') + ' phase ' + i,
        ]),
      )
    }
    assert.ok(await exact(plan, '已完成 2 / 5').isVisible())
    assert.ok(await exact(plan, '当前阶段 3').isVisible())
  }
  await verify()
  check(
    'FE12.sort.restore.' + original,
    await order.isEnabled(),
    '预置服务排序同账号 H015 恢复，本轮、历史两组顺序和正文正确；阶段 3 仍为唯一当前项，2/5',
  )
  const reply = page.waitForResponse((r) => r.url() === api + 'appearance' && r.request().method() === 'PUT')
  await order.selectOption(intended)
  const r = await reply
  await page.waitForFunction(() => {
    const select = document.querySelector('[aria-label="计划阶段顺序"]')
    return select && !select.disabled
  })
  await verify()
  check(
    'FE12.sort.rejected.' + intended,
    r.status() === 422 &&
      writes.filter((x) => x === api + 'appearance').length === 1 &&
      tried &&
      'chatButtons' in tried &&
      'chatSwipeLeft' in tried &&
      !writes.includes(path + '/messages'),
    '面板提交带两个聊天字段的全量 H016 被 422 拒绝，本轮和历史恢复已确认顺序，无重复 PUT 或消息',
  )
}
await pair(() => fixture(narrow, run, permit))
