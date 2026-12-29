import assert from 'node:assert/strict'
import { test } from 'node:test'
import { withWorkspaceFixture } from '../../workspace/fixture.mjs'
import { swipe } from '../../workspace/touch.mjs'
import { panel } from '../panel.mjs'
import { button, draft, phone, prepare } from './workspace.mjs'

async function title(ctx, touch) {
  const { page, input, reads, writes, toggle, plan, ready, menu } = await prepare(ctx, {
    pending: touch,
  })
  const activate = touch ? 'tap' : 'click'
  await toggle[activate]()
  await ready.waitFor()
  assert.equal(await toggle.getAttribute('aria-expanded'), 'true')
  assert.equal(await menu.count(), 0)
  assert.deepEqual(reads, ['plan'])
  if (touch) await button(plan, '缩小工作计划').tap()
  await toggle[activate]()
  await plan.waitFor({ state: 'detached' })
  assert.equal(await toggle.getAttribute('aria-expanded'), 'false')
  assert.ok(await toggle.evaluate((el) => el === document.activeElement))
  assert.equal(await input.inputValue(), draft)
  await toggle.press('Enter')
  await ready.waitFor()
  assert.equal(await toggle.getAttribute('aria-expanded'), 'true')
  await plan.press('Escape')
  await plan.waitFor({ state: 'detached' })
  const view = button(page, touch ? '方案整理中' : '查看计划')
  await view[activate]()
  await ready.waitFor()
  if (touch) await button(plan, '缩小工作计划').tap()
  const original = await plan.elementHandle()
  await view[activate]()
  assert.ok(await original.isVisible())
  assert.deepEqual(reads, ['plan', 'plan', 'plan'])
  assert.deepEqual(writes, [])
  if (touch) {
    await swipe(plan.locator('.progress-body'), 40, 180)
    await plan.waitFor({ state: 'detached' })
    assert.equal(await menu.count(), 0)
    assert.ok(await input.isVisible())
  }
  assert.equal(await input.inputValue(), draft)
}
test('W19-002/004/005/007/009 title and composer preserve the original desktop plan and draft', () =>
  withWorkspaceFixture((ctx) => title(ctx, false)))
test('W19-003/004/006/008/009 touch and keyboard preserve the draft during proposal assembly and direct return', () =>
  withWorkspaceFixture((ctx) => title(ctx, true), phone))

test('W19-485/486 cancel or commit the same compact plan left swipe without another details read', () =>
  withWorkspaceFixture(
    async (ctx) => {
      const { page, input, reads, writes, header, toggle, plan, ready, menu } = await prepare(ctx)
      await toggle.tap()
      await ready.waitFor()
      await button(plan, '缩小工作计划').tap()
      const original = await plan.elementHandle()
      await swipe(header, 290, -200, 0, 'hold')
      assert.equal(await page.locator('.workspace').getAttribute('data-swipe'), 'menu')
      assert.equal(await page.locator('.session-menu-dialog').count(), 0)
      await header.dispatchEvent('touchcancel')
      await page.locator('.workspace[data-swipe]').waitFor({ state: 'detached' })
      assert.ok(await original.isVisible())
      assert.ok(await button(plan, '放大工作计划').isVisible())
      await swipe(header, 290, -200)
      await menu.waitFor()
      assert.equal(await original.evaluate((el) => el.isConnected), false)
      assert.equal(await toggle.getAttribute('aria-expanded'), 'false')
      assert.equal(await menu.count(), 1)
      assert.deepEqual([reads, writes, await input.inputValue()], [['plan'], [], draft])
    },
    { ...phone, personal: { revision: 1, settings: { chatSwipeLeft: 'menu' } } },
  ))

test('W19-019/761/762 ordinary phone chat hides list tools, inert drawer events cannot dismiss a retained plan', () =>
  withWorkspaceFixture(async (ctx) => {
    const { page, row, reads, writes, toggle, plan, ready } = await prepare(ctx)
    await toggle.tap()
    await ready.waitFor()
    assert.equal(await page.locator('.sessions[inert]').count(), 1)
    assert.equal(await page.locator('.tool-rail').count(), 0)
    assert.equal(await button(page, '展开导航侧栏').count(), 0)
    await button(page, '返回会话列表').tap()
    await plan.waitFor({ state: 'detached' })
    await button(page, '展开导航侧栏').tap()
    const scrim = page.locator('.rail-scrim')
    await scrim.waitFor()
    // This synthetic path deliberately exercises handlers behind inert UI.
    await row.dispatchEvent('click')
    await page.locator('.chat-header .plan-toggle').dispatchEvent('click')
    const hidden = page.locator('.session-layers[inert] .plan-window')
    await hidden.waitFor({ state: 'attached' })
    const retained = await hidden.elementHandle()
    await page.locator('.chat-heading h2').dispatchEvent('click')
    await page.locator('.rail-brand .brandmark').dispatchEvent('click')
    assert.equal(await hidden.count(), 1)
    assert.ok(await retained.isHidden())
    assert.ok(await scrim.isVisible())
    await scrim.tap({ position: { x: 374, y: 420 } })
    await ready.waitFor()
    assert.ok(await retained.isVisible())
    assert.deepEqual([reads, writes], [['plan', 'plan'], []])
  }, phone))

async function protectedClick(ctx, touch) {
  const { page, input, reads, writes, toggle, plan, ready } = await prepare(ctx)
  const click = touch ? 'tap' : 'click'
  await toggle[click]()
  await ready.waitFor()
  if (touch) await button(plan, '缩小工作计划').tap()
  const title = page.locator('.chat-heading h2')
  const original = await plan.elementHandle()
  const probes = await title.evaluate(async (el) => {
    const current = document.querySelector('.plan-window')
    const still = () => current.isConnected && !document.querySelector('.workspace.chat-fullscreen')
    const results = []
    async function dispatch(node, cancel = false) {
      const event = new MouseEvent('click', { bubbles: true, cancelable: true })
      if (cancel) event.preventDefault()
      node.dispatchEvent(event)
      await new Promise((resolve) => requestAnimationFrame(resolve))
      results.push(still())
    }
    const selection = window.getSelection()
    selection.selectAllChildren(el)
    const text = selection.toString()
    await dispatch(el)
    const preserved = selection.toString() === text && !!text
    selection.removeAllRanges()
    const getter = window.getSelection
    try {
      window.getSelection = () => null
      await dispatch(el)
    } finally {
      window.getSelection = getter
    }
    await dispatch(el, true)
    await dispatch(el.firstChild)
    for (const [attribute, value] of [
      ['contenteditable', 'false'],
      ['tabindex', '-1'],
      ['role', 'button'],
    ]) {
      const parent = el.appendChild(document.createElement('span'))
      parent.setAttribute(attribute, value)
      await dispatch(parent.appendChild(document.createElement('i')))
      parent.remove()
    }
    return [preserved, ...results]
  })
  assert.deepEqual(probes, Array(8).fill(true))
  await page.getByRole('button', { name: /模型与权限：/ })[click]()
  await page.getByRole('dialog', { name: '模型与权限设置' }).waitFor()
  assert.ok(await original.isHidden())
  await title.dispatchEvent('click')
  assert.equal(await page.locator('.session-layers[inert] .plan-window').count(), 1)
  await button(page, '关闭模型与权限设置')[click]()
  await ready.waitFor()
  assert.ok(await original.isVisible())
  assert.deepEqual([reads, writes, await input.inputValue()], [['plan'], [], draft])
  await title[click]()
  await plan.waitFor({ state: 'detached' })
  assert.equal(await page.locator('.workspace.chat-fullscreen').count(), 0)
}
test('W19-742/743/744/756/757/758/759 desktop selections, nested controls and settings keep one original panel', () =>
  withWorkspaceFixture((ctx) => protectedClick(ctx, false)))
test('W19-745/746/747/756/757/758/759 touch selections, nested controls and settings keep one original panel', () =>
  withWorkspaceFixture((ctx) => protectedClick(ctx, true), phone))

test('W19-029/030/036/039 only the matching pointer can finish a header drag, and child keys keep position', async (t) => {
  const page = await panel(t)
  await page.evaluate(() => task.resolve(0, {}))
  const plan = page.locator('.plan-window')
  const result = await plan.evaluate(async (el) => {
    const captured = []
    el.setPointerCapture = (id) => captured.push(id)
    const dispatch = (target, type, id, isPrimary = true, x = 5) => {
      target.dispatchEvent(
        new PointerEvent(type, {
          bubbles: true,
          pointerId: id,
          isPrimary,
          clientX: x,
          clientY: 10,
          button: 0,
        }),
      )
    }
    const heading = el.querySelector('h2')
    dispatch(el.querySelector('button'), 'pointerdown', 1)
    dispatch(el.querySelector('.progress-body'), 'pointerdown', 2)
    dispatch(heading, 'pointerdown', 3, false)
    dispatch(heading, 'pointerdown', 4)
    dispatch(el, 'lostpointercapture', 5)
    const kept = typeof el.onpointermove === 'function'
    dispatch(el, 'pointermove', 4, true, 33)
    await window.Vue.nextTick()
    const moved = getComputedStyle(el).getPropertyValue('--plan-x')
    dispatch(el, 'lostpointercapture', 4)
    dispatch(el, 'pointermove', 4, true, 55)
    for (const key of ['Home', 'ArrowRight'])
      el.querySelector('button').dispatchEvent(new KeyboardEvent('keydown', { key, bubbles: true }))
    await window.Vue.nextTick()
    const layer = el.closest('.plan-layer')
    layer.parentElement.classList.add('mobile-layout')
    document.documentElement.classList.add('rc-keyboard-open')
    const limits = [430, 174].map((h) => {
      layer.style.setProperty('--app-height', h + 'px')
      return getComputedStyle(layer).maxHeight
    })
    return [
      captured,
      kept,
      !!moved,
      el.onpointermove === null,
      moved === getComputedStyle(el).getPropertyValue('--plan-x'),
      limits,
    ]
  })
  assert.deepEqual(result, [[4], true, true, true, true, ['248px', '72px']])
  assert.deepEqual(await page.evaluate(() => task.writes), [])
})

test('W19-786/787/788 both five-step groups preserve native order, progress and the original active step', async (t) => {
  const page = await panel(t)
  await page.evaluate(async () => {
    const steps = ['completed', 'pending', 'inProgress', 'completed', 'pending'].map((status, i) => ({
      status,
      step: '步骤' + (i + 1),
    }))
    await task.update({ activeTurnId: 'turn', status: 'active' })
    await task.resolve(0, { plan: { turnId: 'turn', steps }, lastPlan: { turnId: 'old', steps } })
  })
  for (const [order, sequence] of [
    ['reverse', [5, 4, 3, 2, 1]],
    ['forward', [1, 2, 3, 4, 5]],
    ['unfinished', [3, 2, 5, 1, 4]],
  ]) {
    await page.getByLabel('计划阶段顺序').selectOption(order)
    for (const group of ['本轮阶段', '上次阶段']) {
      const list = page.getByLabel(group)
      assert.deepEqual(
        await list.locator('li').evaluateAll((items) => items.map((i) => i.value)),
        sequence,
        group + ' ' + order,
      )
      assert.deepEqual(
        await list.locator('[aria-current="step"]').evaluateAll((items) => items.map((i) => i.value)),
        group === '本轮阶段' ? [3] : [],
      )
    }
    assert.equal(await page.getByLabel('已完成阶段').getAttribute('value'), '2')
    assert.equal(await page.getByLabel('已完成阶段').getAttribute('max'), '5')
  }
  assert.deepEqual(await page.evaluate(() => [task.reads.length, task.writes]), [1, []])
})
