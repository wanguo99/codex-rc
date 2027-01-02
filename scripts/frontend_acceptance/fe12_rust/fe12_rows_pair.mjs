import assert from 'node:assert/strict'
import { narrow, button, check, pair, fixture, api } from './registry_fixture.mjs'
import { reader, signal, exact, selectActive } from './plan_fixture.mjs'
let tried
function permit(q) {
  if (reader.permit(q)) return true
  if (tried || q.url() !== api + 'appearance' || q.method() !== 'PUT') return false
  const v = q.postDataJSON()
  if (!Number.isSafeInteger(v.revision) || v.settings?.planStageOrder !== 'forward') return false
  tried = v.settings
  return true
}
async function run(page, writes, activate) {
  const { plan, read, header, path, transcript } = await selectActive(page, activate)
  const input = page.getByLabel('会话消息输入', { exact: true })
  const text = 'Retain isolated draft'
  await input.fill(text)
  await read('plan', () => activate(header))
  const mode = page.locator('.composer-status input[type=checkbox]')
  const regen = button(plan, '重新生成计划')
  const actions = plan.locator('.plan-row button')
  const disabled = plan.locator('button.plan-request:disabled')
  const enabled = plan.locator('button.plan-request:enabled')
  const confirmCount = () => writes.filter((url) => url === path + '/messages').length
  async function announce(value) {
    await signal(value)
    await button(plan, value === 'plan' ? '关闭 Plan' : '开启 Plan').waitFor({ timeout: 20000 })
    await page
      .locator(
        value === 'plan'
          ? '.composer-status input:checked'
          : '.composer-status input[type=checkbox]:not(:checked)',
      )
      .first()
      .waitFor({ state: 'attached' })
  }
  async function layout(key, discuss) {
    if (!discuss) await enabled.waitFor({ timeout: 18000 })
    const forms = await actions.allTextContents()
    const rects = await actions.evaluateAll((nodes) =>
      nodes.map((node) => {
        const { width, top, left, right, bottom } = node.getBoundingClientRect()
        return { width, top, left, right, bottom }
      }),
    )
    assert.deepEqual(
      forms.map((s) => s.trim()),
      [discuss ? '关闭 Plan' : '开启 Plan', discuss ? '更新方案' : '更新计划', '创建或执行'],
    )
    assert.ok(
      rects.every(
        (r, i) =>
          r.width > 0 &&
          Math.abs(r.width - rects[0].width) <= 1 &&
          Math.abs(r.top - rects[0].top) <= 1 &&
          (!i || r.left >= rects[i - 1].right),
      ),
    )
    const box = await regen.boundingBox({ timeout: 1000 }).catch(() => null)
    check(
      'FE12.W19-517.' + key,
      (await mode.first().isChecked()) === discuss &&
        (discuss ? !(await regen.count()) : box && box.y >= rects[1].bottom && (await regen.isEnabled())),
      '三按钮顺序、等宽同排、输入区复选框和下方重新生成的可见性',
    )
    if (discuss) return
    const question = page.waitForEvent('dialog')
    const click = activate(regen)
    const d = await question
    assert.equal(d.type(), 'confirm')
    assert.equal(d.message(), '向 Codex 发消息重新划分阶段？收到有效清单前会保留原进度。')
    await d.dismiss()
    await click
    check(
      'FE12.W19-350.cancel.' + key,
      !confirmCount() && (await regen.isEnabled()) && (await input.inputValue()) === text,
      '取消重新划分后无发信，按钮仍可用，输入草稿不变',
    )
  }
  await announce('default')
  const first = await read('plan', () => signal('earlier'))
  await exact(plan, '当前阶段 3').waitFor()
  check(
    'FE12.W19-105.auto',
    first.plan?.steps.length === 5 && first.plan.turnId === first.thread.activeTurnId,
    '无手动刷新时有效更新使 H088 自动回读同轮五项',
  )
  await layout('current', false)
  await announce('plan')
  await layout('discussion', true)
  await announce('default')
  const advance = async (step) => {
    await signal(step)
    await transcript.getByText(new RegExp(step)).first().waitFor()
    return read('plan', () => activate(button(plan, '刷新')))
  }
  const past = await advance('next')
  await exact(plan, '上次进行到阶段 3').waitFor()
  assert.ok(!past.plan && past.lastPlan?.steps.length === 5)
  await layout('previous', false)
  const both = await advance('current')
  await exact(plan, '当前阶段 3').waitFor()
  assert.ok(both.plan?.steps.length === 5 && both.lastPlan?.steps.length === 5)
  await layout('both', false)
  const order = plan.getByLabel('计划阶段顺序', { exact: true })
  assert.equal(await order.inputValue(), 'reverse')
  const reply = page.waitForResponse((r) => r.url() === api + 'appearance' && r.request().method() === 'PUT')
  await order.selectOption('forward')
  const r = await reply
  assert.ok(tried && writes.filter((x) => x === api + 'appearance').length === 1)
  await page.waitForFunction(() => {
    const select = document.querySelector('[aria-label="计划阶段顺序"]')
    return select && !select.disabled
  })
  const value = await order.inputValue()
  const supported =
    r.status() === 200 && value === 'forward' && (await r.json()).settings.planStageOrder === 'forward'
  const rejected = r.status() === 422 && value === 'reverse'
  check(
    supported ? 'FE12.H016.order.saved' : 'FE12.H016.order.rejected',
    (supported || rejected) && !confirmCount() && (await input.inputValue()) === text,
    JSON.stringify({
      status: r.status(),
      value,
      chatButtons: 'chatButtons' in tried,
      chatSwipeLeft: 'chatSwipeLeft' in tried,
    }),
  )
}
await pair(() => fixture(narrow, run, permit))
