import assert from 'node:assert/strict'
import test from 'node:test'
import { withWorkspaceFixture } from '../workspace/fixture.mjs'
import { commonSessionActions, openSessionMenu } from '../session-inspection.mjs'
import { button, draft, prepare } from '../tasks/review/workspace.mjs'

const narrow = { viewport: { width: 320, height: 568 }, hasTouch: true }

test('FE13.5 W19-089/094/095/103/104 returning from a child restores the scrolled parent group and selection', () =>
  withWorkspaceFixture(async (ctx) => {
    const { page, a } = ctx
    const { input, path, scope, writes } = await prepare(ctx)
    const reads = []
    const children = Array.from({ length: 30 }, (_, i) => ({
      id: 'synthetic-' + i,
      title: '已归组任务 ' + i,
      status: i < 4 ? 'active' : 'notLoaded',
    }))
    await page.route(path + 'details?*', (route) => {
      const req = route.request()
      assert.equal(req.method(), 'GET')
      reads.push(new URL(req.url()).searchParams.get('section'))
      return route.fulfill({ json: { ...scope, thread: a, children: { items: children, more: false } } })
    })
    const child = children[22]
    await page.route(path + 'children/*/transcript?*', (route) => {
      const req = route.request()
      const url = new URL(req.url())
      assert.equal(req.method(), 'GET')
      assert.equal(url.searchParams.get('epoch'), scope.epoch)
      reads.push(url.pathname.split('/').at(-2))
      return route.fulfill({
        json: {
          ...scope,
          threadId: child.id,
          nextCursor: null,
          turns: [
            {
              id: 'scoped',
              status: 'completed',
              items: [{ id: 'item', type: 'agentMessage', text: '当前子对话' }],
            },
          ],
        },
      })
    })
    await button(commonSessionActions(await openSessionMenu(page)), '子智能体').tap()
    const agents = page.getByRole('dialog', { name: '子智能体', exact: true })
    const body = agents.locator('.progress-body')
    const row = agents.getByText(child.title, { exact: true })
    await agents.getByText('历史记录 · 26').tap()
    await row.evaluate((el) => el.scrollIntoView({ block: 'center' }))
    const top = await body.evaluate((el) => el.scrollTop)
    assert.ok(top > 300)
    await row.tap()
    await agents.getByText('当前子对话').waitFor()
    assert.equal(await body.evaluate((el) => el.scrollTop), 0)
    assert.equal(await agents.locator('input,textarea').count(), 0)
    await button(agents, '返回子智能体').tap()
    await row.waitFor()
    assert.equal(await body.evaluate((el) => el.scrollTop), top)
    assert.ok(await row.evaluate((el) => el.closest('button') === document.activeElement))
    assert.deepEqual(reads, ['children', child.id])
    children[22].status = 'active'
    await button(agents, '刷新').tap()
    await agents.getByText('5 个活跃').waitFor()
    assert.equal(await agents.locator('section .agent-row').filter({ hasText: child.title }).count(), 1)
    await row.tap()
    await agents.getByText('当前子对话').waitFor()
    await button(agents, '返回子智能体').tap()
    await row.waitFor()
    assert.ok(await row.evaluate((el) => el.closest('button') === document.activeElement))
    assert.deepEqual(reads, ['children', child.id, 'children', child.id])
    await button(agents, '关闭子智能体').tap()
    assert.equal(await input.inputValue(), draft)
    assert.deepEqual([writes, ctx.commandWrites, ctx.lifecycleWrites], [[], [], []])
  }, narrow))

async function windowFixture(ctx) {
  const { a } = ctx
  Object.assign(a, { status: 'active', activeTurnId: 'current', planRevision: 'f'.repeat(64) })
  const { page, input, path, scope, plan, writes, toggle } = await prepare(ctx)
  const steps = ['completed', 'pending', 'inProgress', 'pending'].map((status, i) => ({
    status,
    step: i === 2 ? '阶段的完整说明'.repeat(50) : '阶段短文' + i,
  }))
  let reads = 0
  await page.route(path + 'details?*', (route) => {
    const req = route.request()
    assert.equal(req.method(), 'GET')
    assert.equal(new URL(req.url()).searchParams.get('section'), 'plan')
    reads++
    return route.fulfill({
      json: { ...scope, thread: a, plan: { turnId: 'current', steps }, lastPlan: { turnId: 'old', steps } },
    })
  })
  async function open() {
    await toggle.click()
    await plan.getByText('当前阶段 3', { exact: true }).waitFor()
  }
  async function reopen() {
    await button(plan, '关闭工作计划').click()
    await plan.waitFor({ state: 'detached' })
    await open()
  }
  await open()
  const verify = async () => {
    assert.equal(reads, 2)
    assert.deepEqual([writes, ctx.commandWrites, ctx.lifecycleWrites], [[], [], []])
    assert.equal(await input.inputValue(), draft)
  }
  return { page, plan, input, reopen, verify }
}

test('FE13.5 W19-027/035/038/109/112/117/786–788 desktop resize, reset, independent folding and sorting', () =>
  withWorkspaceFixture(async (ctx) => {
    const { page, plan, reopen, verify } = await windowFixture(ctx)
    const geometry = () => plan.evaluate((el) => [el.offsetWidth, el.offsetHeight])
    const memory = () => page.evaluate(() => JSON.parse(localStorage.getItem('rc.planSize')))
    const [width, height] = await geometry()
    assert.ok(width <= 448 && height <= 600)
    await plan.focus()
    await page.keyboard.press('Shift+ArrowLeft')
    await page.keyboard.press('Shift+ArrowDown')
    assert.deepEqual(await geometry(), [width + 24, height + 24])
    assert.deepEqual(await memory(), await geometry())
    await reopen()
    assert.deepEqual(await geometry(), [width + 24, height + 24])
    await plan.focus()
    await page.keyboard.press('Home')
    assert.deepEqual(await geometry(), [width, height])
    assert.equal(await memory(), null)
    const excerpt = plan.locator('.plan-excerpt summary')
    const line = await excerpt
      .locator('.task-text')
      .evaluate((el) => [
        el.clientHeight,
        parseFloat(getComputedStyle(el).lineHeight),
        el.scrollWidth > el.clientWidth,
      ])
    assert.ok(line[2] && line[0] <= line[1] + 1)
    await excerpt.click()
    assert.ok((await excerpt.boundingBox()).height > line[0])
    await excerpt.click()
    const now = plan.getByLabel('本轮阶段')
    const past = plan.getByLabel('上次阶段')
    assert.ok(await now.isVisible())
    assert.ok(await past.isHidden())
    await now.locator('li[value="3"] summary').click()
    await plan.getByText('上次阶段', { exact: true }).click()
    await past.waitFor()
    for (const [value, order] of [
      ['unfinished', [3, 2, 4, 1]],
      ['forward', [1, 2, 3, 4]],
      ['reverse', [4, 3, 2, 1]],
    ]) {
      const sort = plan.getByLabel('计划阶段顺序')
      await sort.selectOption(value)
      await sort.and(plan.locator(':enabled')).waitFor()
      for (const group of [now, past])
        assert.deepEqual(await group.locator('li').evaluateAll((rows) => rows.map((el) => el.value)), order)
      assert.ok(await now.locator('li[value="3"] p').isHidden())
      assert.ok(await past.locator('li[value="3"] p').isVisible())
      assert.equal(await plan.locator('[aria-current=step]').count(), 1)
      assert.equal(await now.locator('[aria-current=step]').getAttribute('value'), '3')
    }
    await verify()
  }))

test('FE13.5 W19-038/039/040/041/517 the phone plan leaves room for the keyboard and reopens at full size', () =>
  withWorkspaceFixture(async (ctx) => {
    const { page, plan, input, reopen, verify } = await windowFixture(ctx)
    const initial = await plan.boundingBox()
    await button(plan, '缩小工作计划').tap()
    assert.ok((await plan.boundingBox()).height < initial.height)
    await input.focus()
    async function visual(height) {
      await page.evaluate((height) => {
        Object.defineProperty(visualViewport, 'height', { configurable: true, value: height })
        visualViewport.dispatchEvent(new Event('resize'))
      }, height)
      await page.waitForFunction(
        (height) => document.documentElement.style.getPropertyValue('--app-height') === height + 'px',
        height,
      )
    }
    await visual(392)
    await page.locator('html.rc-keyboard-open').waitFor()
    const inputRect = await input.boundingBox()
    const reduced = await plan.boundingBox()
    assert.ok(reduced.y + reduced.height <= inputRect.y)
    assert.ok(inputRect.y + inputRect.height <= 392)
    assert.equal(await input.inputValue(), draft)
    await visual(568)
    await page.locator('html.rc-keyboard-open').waitFor({ state: 'detached' })
    await reopen()
    assert.deepEqual(await plan.boundingBox(), initial)
    const buttons = await plan
      .locator('.plan-row button')
      .evaluateAll((list) => list.map((el) => [el.offsetTop, el.offsetWidth]))
    assert.deepEqual(await plan.locator('.plan-row button').allInnerTexts(), [
      '开启 Plan',
      '更新计划',
      '创建或执行',
    ])
    assert.equal(buttons.length, 3)
    assert.ok(buttons.every(([top, width]) => top === buttons[0][0] && Math.abs(width - buttons[0][1]) <= 1))
    await verify()
  }, narrow))

test('FE13-I113 W19-491/495/499/503 only the focused plan consumes keyboard resizing', () =>
  withWorkspaceFixture(async (ctx) => {
    const { page, plan, input, reopen, verify } = await windowFixture(ctx)
    const geometry = () =>
      plan.evaluate((el) => [el.offsetLeft, el.offsetTop, el.offsetWidth, el.offsetHeight])
    const initial = await geometry()
    const [x, y, width, height] = initial
    await plan.focus()
    for (const [key, expected] of [
      ['ArrowLeft', [x - 24, y, width, height]],
      ['ArrowUp', [x - 24, y - 24, width, height]],
      ['ArrowRight', [x, y - 24, width, height]],
      ['ArrowDown', initial],
      ['Shift+ArrowLeft', [x - 24, y, width + 24, height]],
      ['Shift+ArrowUp', [x - 24, y, width + 24, height - 24]],
      ['Shift+ArrowRight', [x, y, width, height - 24]],
      ['Shift+ArrowDown', initial],
    ]) {
      await page.keyboard.press(key)
      assert.deepEqual(await geometry(), expected, key)
    }
    const select = plan.getByLabel('计划阶段顺序')
    await select.focus()
    // Observe the event after it bubbles past the panel, before native default actions.
    assert.ok(
      await select.evaluate((el) =>
        el.dispatchEvent(
          new KeyboardEvent('keydown', { bubbles: true, cancelable: true, key: 'ArrowLeft', shiftKey: true }),
        ),
      ),
    )
    await input.focus()
    await input.evaluate((el) => el.setSelectionRange(1, 1))
    await page.keyboard.press('Shift+ArrowRight')
    assert.deepEqual(await input.evaluate((el) => [el.selectionStart, el.selectionEnd]), [1, 2])
    assert.deepEqual(await geometry(), initial)
    await plan.focus()
    await page.keyboard.press('Shift+ArrowLeft')
    await reopen()
    assert.deepEqual(await geometry(), [x - 24, y, width + 24, height])
    const viewport = page.viewportSize()
    await page.setViewportSize({ width: 840, height: 300 })
    const bounds = await plan.boundingBox()
    assert.ok(
      bounds.x >= 0 && bounds.y >= 0 && bounds.x + bounds.width <= 840 && bounds.y + bounds.height <= 300,
    )
    await page.setViewportSize(viewport)
    await plan.focus()
    await page.keyboard.press('Home')
    assert.deepEqual(await geometry(), initial)
    assert.equal(await page.evaluate(() => localStorage.getItem('rc.planSize')), null)
    await page.keyboard.press('Escape')
    await plan.waitFor({ state: 'detached' })
    assert.ok(
      await button(page.locator('.chat-header'), '工作计划').evaluate((el) => document.activeElement === el),
    )
    await verify()
  }))
