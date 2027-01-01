import assert from 'node:assert/strict'
import test from 'node:test'
import { withWorkspaceFixture } from './fixture.mjs'
import { loginWorkspace } from './login.mjs'
import { swipe, touchDrag } from './touch.mjs'
import {
  allSessionActions,
  commonSessionActions,
  openSessionMenu,
  sessionActionList,
} from '../session-inspection.mjs'

const mobile = { viewport: { width: 375, height: 667 }, hasTouch: true }
const narrow = { ...mobile, viewport: { width: 320, height: 568 } }
const sections = ['子智能体', '任务目标', '工作计划']
const draftText = '保留未发送草稿'
const base = '**/targets/east/threads/shared'
const button = (root, name) => root.getByRole('button', { name, exact: true })
const changes = /创建目标|编辑目标|暂停目标|恢复目标|清除目标/
const stageOrder = (panel) => panel.getByRole('combobox', { name: '计划阶段顺序' })

async function checkOrderPosition(panel, label) {
  const select = stageOrder(panel)
  await select.scrollIntoViewIfNeeded()
  const box = await select.boundingBox()
  const title = await panel.getByText(label, { exact: true }).boundingBox()
  assert.ok(box.x > title.x + title.width)
  assert.ok(Math.abs(box.y + box.height / 2 - title.y - title.height / 2) < 4)
  assert.ok(box.height >= 44)
  await fits(panel)
}

async function fits(panel) {
  assert.ok(
    await panel.evaluate(
      (el) =>
        document.documentElement.scrollWidth <= innerWidth + 1 &&
        el.getBoundingClientRect().left >= -1 &&
        el.getBoundingClientRect().right <= innerWidth + 1 &&
        [el, ...el.querySelectorAll('.dialog-body')].every((box) => box.scrollWidth <= box.clientWidth + 1),
    ),
  )
}

async function open(page, name) {
  const menu = await openSessionMenu(page)
  const common = commonSessionActions(menu)
  for (const section of sections) await button(common, section).waitFor()
  assert.equal(
    await menu.getByRole('button', { name: '任务进度', exact: true, includeHidden: true }).count(),
    0,
  )
  await fits(menu)
  await button(common, name).click()
  const panel = page.getByRole('dialog', { name, exact: true })
  await panel.getByRole('heading', { name, exact: true }).waitFor()
  return panel
}

async function close(page, panel, name) {
  await fits(panel)
  await button(panel, '关闭' + name).click()
  await panel.waitFor({ state: 'hidden' })
  const draft = page.getByLabel('会话消息输入')
  await draft.waitFor()
  assert.equal(await draft.inputValue(), draftText)
}

async function setup(ctx, details, legacy = false) {
  const { page, versions, a, sessionRow } = ctx
  page.setDefaultTimeout(6000)
  ctx.updateAttention(false, undefined, false)
  const scope = { targetId: 'east', epoch: versions.east.epoch, threadId: 'shared' }
  const calls = []
  const requests = []
  await page.route(base + '/details*', (route) => {
    assert.equal(route.request().method(), 'GET')
    const section = new URL(route.request().url()).searchParams.get('section')
    requests.push(section)
    const result = details(calls)
    // Older servers can still include unrelated fields in a scoped response.
    const content = legacy ? result : { [section]: result[section] }
    if (section === 'plan') {
      for (const field of [
        'proposal',
        'proposalPending',
        'adoptedProposal',
        'lastPlan',
        'planConfirmedAt',
        'lastPlanConfirmedAt',
      ]) {
        if (field in result) content[field] = result[field]
      }
    }
    if (section === 'goal' && result.adoptedProposal) content.adoptedProposal = result.adoptedProposal
    return route.fulfill({ json: { ...scope, thread: a, ...content } })
  })
  await page.route(base + '/goal', (route) => {
    assert.equal(route.request().method(), 'PATCH')
    const body = route.request().postDataJSON()
    calls.push(body)
    return route.fulfill({
      json: {
        ...scope,
        action: 'goal',
        state: 'confirmed',
        operationId: body.operationId,
        reviewed: false,
        updatedAt: 3,
      },
    })
  })
  await loginWorkspace(ctx)
  const entry = sessionRow('项目 A')
  await entry.locator('.row-more').click()
  assert.deepEqual(
    (await entry.locator('.row-quick-actions button').allTextContents()).map((text) => text.trim()),
    ['置顶', '勿扰', '重命名', '删除'],
  )
  await entry.locator('.row-more').click()
  await entry.locator('.thread-row').click()
  await page.getByLabel('会话消息输入').fill(draftText)
  return { calls, scope, requests }
}

function noOtherWrites(ctx) {
  assert.deepEqual(ctx.lifecycleWrites, [])
  assert.deepEqual(ctx.commandWrites, [])
  assert.deepEqual(ctx.interactionWrites, [])
  assert.deepEqual(ctx.settingsWrites, [])
}

const proposal = {
  text: '## 合成方案\n\n1. 核对编辑器\n2. 验收窄屏布局',
  itemId: 'proposal-item',
  turnId: 'proposal-turn',
  revision: 'b'.repeat(64),
  truncated: false,
}
const discussion = {
  collaborationMode: 'plan',
  modeRevision: 'd'.repeat(64),
  proposalRevision: proposal.revision,
}

for (const touch of [false, true]) {
  test('plan window: dismiss on ' + (touch ? 'a blank chat tap without fullscreen' : 'a reply click'), () =>
    withWorkspaceFixture(
      async (ctx) => {
        const { page } = ctx
        const { calls } = await setup(ctx, () => ({ proposal }))
        const toggle = button(page.locator('.chat-header'), '工作计划')
        const plan = await open(page, '工作计划')
        await plan.getByRole('heading', { name: '合成方案' }).click()
        assert.equal(await stageOrder(plan).count(), 0)
        assert.equal(await toggle.getAttribute('aria-expanded'), 'true')
        const chat = page.getByRole('region', { name: '会话消息', exact: true })
        if (touch) await chat.tap({ position: { x: 2, y: 30 } })
        else await chat.getByText('项目 A 最近消息', { exact: true }).click({ position: { x: 5, y: 5 } })
        await plan.waitFor({ state: 'detached' })
        assert.equal(await toggle.getAttribute('aria-expanded'), 'false')
        assert.equal(await page.getByRole('dialog', { name: '会话管理' }).count(), 0)
        assert.equal(await page.locator('.workspace.chat-fullscreen').count(), 0)
        const input = page.getByLabel('会话消息输入')
        assert.ok(await input.isVisible())
        assert.equal(await input.inputValue(), draftText)
        await toggle.click()
        await plan.waitFor()
        await page.locator('.chat-heading h2').click()
        await plan.waitFor({ state: 'detached' })
        if (touch) {
          await chat.tap({ position: { x: 2, y: 30 } })
          await page.locator('.workspace.chat-fullscreen').waitFor()
        }
        assert.deepEqual(calls, [])
        noOtherWrites(ctx)
      },
      touch ? mobile : {},
    ),
  )
}

test('plan window: desktop checklist leaves chat usable, moves, resets and closes on a scope change', () =>
  withWorkspaceFixture(async (ctx) => {
    const { page, sessionRow } = ctx
    const { calls, requests } = await setup(ctx, () => ({ proposal }))
    const toggle = button(page.locator('.chat-header'), '工作计划')
    const plan = page.getByRole('dialog', { name: '工作计划', exact: true })
    const input = page.getByLabel('会话消息输入')
    assert.equal(await toggle.getAttribute('aria-expanded'), 'false')
    await toggle.click()
    await plan.getByRole('heading', { name: '合成方案' }).waitFor()
    assert.equal(await toggle.getAttribute('aria-expanded'), 'true')
    assert.notEqual(await plan.getAttribute('aria-modal'), 'true')
    assert.equal(await page.locator('.modal-scrim:visible').count(), 0)
    const initial = await plan.boundingBox()
    const grip = await plan.locator('.plan-grip').boundingBox()
    await page.mouse.move(grip.x + 6, grip.y + 18)
    await page.mouse.down()
    await page.mouse.move(grip.x - 94, grip.y + 58, { steps: 5 })
    await page.mouse.up()
    const larger = await plan.boundingBox()
    assert.equal(larger.width, initial.width + 100)
    assert.ok(Math.abs(larger.height - initial.height - 40) < 1)
    await toggle.click()
    await plan.waitFor({ state: 'hidden' })
    await toggle.click()
    await plan.waitFor()
    assert.equal((await plan.boundingBox()).width, larger.width)
    assert.ok(Math.abs((await plan.boundingBox()).height - larger.height) < 1)
    await plan.focus()
    await page.keyboard.press('Shift+ArrowRight')
    assert.equal((await plan.boundingBox()).width, larger.width - 24)
    await page.keyboard.press('Home')
    assert.deepEqual(await plan.boundingBox(), initial)
    assert.equal(await page.evaluate(() => localStorage.getItem('rc.planSize')), null)
    const bar = await plan.locator('.task-title').boundingBox()
    await page.mouse.move(bar.x + 8, bar.y + 10)
    await page.mouse.down()
    await page.mouse.move(bar.x - 192, bar.y + 90, { steps: 5 })
    await page.mouse.up()
    const moved = await plan.boundingBox()
    assert.ok(Math.abs(initial.x - moved.x - 200) <= 1 && Math.abs(moved.y - initial.y - 80) <= 1)
    await input.click()
    await input.fill('边看计划边补充')
    assert.ok(await plan.isVisible())
    await button(plan, '刷新').click()
    await plan.getByRole('heading', { name: '合成方案' }).waitFor()
    assert.deepEqual(await plan.boundingBox(), moved)
    await plan.focus()
    await page.keyboard.press('ArrowLeft')
    assert.ok((await plan.boundingBox()).x < moved.x)
    await page.keyboard.press('Home')
    assert.deepEqual(await plan.boundingBox(), initial)
    await page.keyboard.press('Escape')
    await plan.waitFor({ state: 'hidden' })
    assert.ok(await toggle.evaluate((el) => el === document.activeElement))
    await toggle.click()
    await plan.getByRole('heading', { name: '合成方案' }).waitFor()
    await toggle.click()
    await plan.waitFor({ state: 'hidden' })
    assert.equal(await input.inputValue(), '边看计划边补充')
    await open(page, '工作计划')
    await plan.getByRole('heading', { name: '合成方案' }).waitFor()
    await sessionRow('项目 B').locator('.thread-row').click()
    await plan.waitFor({ state: 'detached' })
    assert.equal(await toggle.getAttribute('aria-expanded'), 'false')
    assert.deepEqual(requests, ['plan', 'plan', 'plan', 'plan', 'plan'])
    assert.deepEqual(calls, [])
    noOtherWrites(ctx)
  }))

test('plan window: narrow touchscreen drag stays in bounds and back to list dismisses the plan', () =>
  withWorkspaceFixture(
    async (ctx) => {
      const { page } = ctx
      const { requests } = await setup(ctx, () => ({ proposal }))
      const toggle = button(page.locator('.chat-header'), '工作计划')
      const plan = page.getByRole('dialog', { name: '工作计划', exact: true })
      await toggle.tap()
      await plan.getByRole('heading', { name: '合成方案' }).waitFor()
      await fits(plan)
      const expanded = await plan.boundingBox()
      assert.ok(expanded.width >= 300 && expanded.height >= 490)
      await button(plan, '缩小工作计划').tap()
      const initial = await plan.boundingBox()
      assert.ok(initial.height < expanded.height - 100)
      const { x, y } = await plan.locator('.task-title').boundingBox()
      if (page.context().browser().browserType().name() === 'chromium') {
        const client = await page.context().newCDPSession(page)
        const touch = (type, dy) =>
          client.send('Input.dispatchTouchEvent', { type, touchPoints: dy ? [{ x: x + 5, y: y + dy }] : [] })
        await touch('touchStart', 10)
        await touch('touchMove', 70)
        await touch('touchMove', 340)
        await touch('touchEnd')
        await client.detach()
      } else {
        await page.mouse.move(x + 5, y + 10)
        await page.mouse.down()
        await page.mouse.move(x + 5, y + 340, { steps: 5 })
        await page.mouse.up()
      }
      const bottom = await plan.boundingBox()
      assert.ok(bottom.y > initial.y + 70 && bottom.y + bottom.height <= 568)
      await page.setViewportSize({ width: 568, height: 320 })
      await page.waitForFunction(
        () => document.querySelector('.plan-window')?.getBoundingClientRect().bottom <= 320,
      )
      await fits(plan)
      await button(page, '返回会话列表').tap()
      await plan.waitFor({ state: 'detached' })
      assert.deepEqual(requests, ['plan'])
      noOtherWrites(ctx)
    },
    { ...mobile, terminal: true, viewport: { width: 320, height: 568 } },
  ))

test('plan window: a right swipe follows the entry path and restores the compact plan and scroll', () =>
  withWorkspaceFixture(async (ctx) => {
    const { page, a } = ctx
    Object.assign(a, discussion)
    const long = { ...proposal, text: proposal.text + '\n\n' + '继续讨论方案。\n\n'.repeat(25) }
    const { calls } = await setup(ctx, () => ({ proposal: long, goal: { goal: null } }))
    const plan = page.getByRole('dialog', { name: '工作计划', exact: true })
    const goal = page.getByRole('dialog', { name: '任务目标', exact: true })
    const menu = page.getByRole('dialog', { name: '会话管理', exact: true })
    const body = plan.locator('.dialog-body')
    const back = (panel) => swipe(panel.locator('.dialog-body'), 66, 184)
    await button(page.locator('.chat-header'), '工作计划').tap()
    await button(plan, '创建目标').waitFor()
    assert.equal(await page.locator('.session-menu-dialog').count(), 0)
    await swipe(plan.locator('.task-title'), 65, 150)
    await swipe(button(plan, '更新方案'), 65, 150)
    await swipe(body, 65, 140, 145)
    await swipe(body, 12, 155)
    await swipe(body, 230, -152)
    await swipe(body, 65, 143, 0, 'touchcancel')
    await page.waitForTimeout(260)
    assert.ok(await plan.isVisible())
    await button(plan, '缩小工作计划').tap()
    await plan.focus()
    await page.keyboard.press('ArrowDown')
    const moved = await plan.boundingBox()
    // The goal button is now in the first row. Tap its visible lower half
    // without letting locator.tap() scroll the panel back to the top.
    const offset = 24
    await body.evaluate((el, top) => (el.scrollTop = top), offset)
    const create = await button(plan, '创建目标').boundingBox()
    await page.touchscreen.tap(create.x + create.width / 2, create.y + create.height * 0.75)
    const objective = goal.getByLabel('目标内容', { exact: true })
    await objective.waitFor()
    await swipe(objective, 65, 150)
    await objective.fill('保留编辑中的目标')
    await back(goal)
    await page.waitForTimeout(250)
    assert.equal(await objective.inputValue(), '保留编辑中的目标')
    await objective.fill(long.text)
    await objective.blur()
    await back(goal)
    await button(plan, '放大工作计划').waitFor()
    await button(plan, '创建目标').waitFor()
    assert.deepEqual(await plan.boundingBox(), moved)
    await page.waitForFunction(
      (top) => document.querySelector('.plan-window .dialog-body')?.scrollTop === top,
      offset,
    )
    await back(plan)
    await plan.waitFor({ state: 'detached' })
    assert.equal(await menu.count(), 0)
    assert.equal(await page.getByLabel('会话消息输入').inputValue(), draftText)
    await openSessionMenu(page)
    const common = commonSessionActions(menu)
    const upper = sessionActionList(menu)
    await button(upper, '工作计划').waitFor()
    await button(common, '工作计划').tap()
    await button(plan, '创建目标').tap()
    await swipe(goal.locator('.dialog-body'), 66, 180, 0, 'hold')
    assert.equal(await page.locator('.session-menu-dialog').isVisible(), false)
    await goal.dispatchEvent('touchcancel')
    await page.locator('[data-swipe=task]').waitFor({ state: 'detached' })
    const drag = await touchDrag(page)
    const preview = goal.getByText('根据工作计划创建目标', { exact: true })
    await preview.scrollIntoViewIfNeeded()
    await drag(preview, 70, 160)
    await button(plan, '创建目标').waitFor()
    const heading = plan.getByRole('heading', { name: '合成方案' })
    await heading.scrollIntoViewIfNeeded()
    await drag(heading, 70, 160)
    await menu.waitFor()
    assert.ok(await button(common, '工作计划').evaluate((el) => document.activeElement === el))
    await button(upper, '复制会话 ID').waitFor()
    await button(common, '任务目标').tap()
    await button(goal, '查看工作计划').tap()
    await button(plan, '创建目标').waitFor()
    await back(plan)
    await button(goal, '查看工作计划').waitFor()
    await back(goal)
    await menu.waitFor()
    assert.deepEqual(calls, [])
    noOtherWrites(ctx)
  }, mobile))

test('plan window: reveal the same scrolled menu during a swipe, then swipe again to reach chat', () =>
  withWorkspaceFixture(async (ctx) => {
    const { page } = ctx
    const { calls, requests } = await setup(ctx, () => ({ proposal }))
    const menu = await openSessionMenu(page)
    const original = await menu.elementHandle()
    const actions = sessionActionList(menu)
    const trigger = button(actions, '工作计划')
    const grid = actions.locator('.menu-grid')
    await trigger.evaluate((el) => el.scrollIntoView({ block: 'center' }))
    const y = await grid.evaluate((el) => el.scrollTop)
    assert.ok(y > 0)
    await trigger.tap()
    const plan = page.getByRole('dialog', { name: '工作计划', exact: true })
    const body = plan.locator('.dialog-body')
    await button(plan, '缩小工作计划').tap()
    await button(plan, '放大工作计划').waitFor()
    await plan.getByRole('heading', { name: '合成方案' }).waitFor()
    const settled = () => page.locator('[data-swipe=task]').waitFor({ state: 'detached' })
    assert.equal(await original.isVisible(), false)
    await swipe(body, 60, 274, 0, 'hold')
    assert.ok(await original.isVisible())
    assert.ok(
      await original.evaluate((el) => {
        const layer = el.closest('.session-menu-scrim')
        const rect = el.getBoundingClientRect()
        const hit = document.elementFromPoint(rect.left + 16, rect.top + 16)
        return (
          layer.inert &&
          layer.getAttribute('aria-hidden') === 'true' &&
          Number(getComputedStyle(layer).opacity) > 0 &&
          hit &&
          !hit.closest('.chat,.sessions,.session-menu-scrim')
        )
      }),
    )
    assert.equal(await menu.count(), 0)
    await body.dispatchEvent('touchcancel')
    await settled()
    assert.ok(await plan.isVisible())
    assert.equal(await original.isVisible(), false)
    await swipe(body, 60, 176)
    await menu.waitFor()
    assert.ok(await original.evaluate((el) => el === document.querySelector('.session-menu-dialog')))
    assert.ok(await trigger.evaluate((el) => el === document.activeElement))
    assert.equal(await grid.evaluate((el) => el.scrollTop), y)
    await swipe(menu, 60, 180)
    await menu.waitFor({ state: 'detached' })
    assert.equal(await page.getByLabel('会话消息输入').inputValue(), draftText)
    assert.deepEqual(requests, ['plan'])
    assert.deepEqual(calls, [])
    noOtherWrites(ctx)
  }, narrow))

test('task progress: on a short phone the replacement confirmation is visible and reachable', () =>
  withWorkspaceFixture(
    async (ctx) => {
      const { page } = ctx
      const { calls } = await setup(ctx, () => ({
        goal: { goal: { status: 'active', revision: 'd'.repeat(64), updatedAt: 9, objective: '原始要求' } },
      }))
      const panel = await open(page, '任务目标')
      await button(panel, '重新制定目标').tap()
      await panel.getByLabel('目标内容').fill('新要求及验收条件')
      await fits(panel)
      const confirm = button(panel, '确认替换目标')
      assert.ok(await confirm.isEnabled())
      assert.ok(
        await confirm.evaluate((el) => {
          const r = el.getBoundingClientRect()
          return (
            r.height >= 44 &&
            r.bottom <= innerHeight &&
            el.contains(document.elementFromPoint(r.x + r.width / 2, r.y + r.height / 2))
          )
        }),
      )
      await button(panel, '取消').tap()
      assert.deepEqual(calls, [])
      noOtherWrites(ctx)
    },
    { ...mobile, viewport: { width: 320, height: 568 } },
  ))

test('plan window: returning from a goal restores expanded sections only for the same version and role', () =>
  withWorkspaceFixture(async (ctx) => {
    const { page, a } = ctx
    Object.assign(a, discussion)
    const details = {
      proposal: { ...proposal, text: proposal.text + '\n\n' + '方案正文。\n\n'.repeat(50) },
      adoptedProposal: { ...proposal, revision: 'a'.repeat(64), text: '已经采用的方案' },
      plan: { turnId: 'now', steps: [{ step: '当前步骤', status: 'completed' }] },
      lastPlan: { turnId: 'past', steps: [{ step: '上次步骤', status: 'completed' }] },
      goal: { goal: null },
    }
    const { calls } = await setup(ctx, () => details)
    const panel = await open(page, '工作计划')
    const body = panel.locator('.dialog-body')
    const title = (name) => panel.getByText(name, { exact: true })
    const expanded = (name) => title(name).evaluate((el) => el.closest('details').open)
    for (const name of ['全部阶段', '上次阶段', '最新方案', '开工时的方案']) await title(name).tap()
    const position = await body.evaluate((el) => {
      el.scrollTop = el.scrollHeight
      return el.scrollTop
    })
    assert.ok(position > 500)
    // The action is now above the proposal. Activate it without Playwright
    // scrolling the reading position back to the top before navigation.
    await button(panel, '创建目标').evaluate((el) => el.click())
    const goal = page.getByRole('dialog', { name: '任务目标', exact: true })
    await goal.getByLabel('目标内容', { exact: true }).waitFor()
    await swipe(goal.locator('.dialog-body'), 66, 184)
    await button(panel, '创建目标').waitFor()
    assert.equal(await expanded('全部阶段'), false)
    for (const name of ['上次阶段', '最新方案', '开工时的方案']) assert.equal(await expanded(name), true)
    assert.ok(Math.abs((await body.evaluate((el) => el.scrollTop)) - position) < 3)

    details.adoptedProposal = details.proposal
    details.proposal = { ...proposal, text: '新一版方案', revision: 'c'.repeat(64) }
    details.lastPlan = details.plan
    details.plan = { turnId: 'next', steps: [{ step: '另一轮步骤', status: 'completed' }] }
    await button(panel, '刷新').tap()
    await title('另一轮步骤').waitFor()
    for (const name of ['上次阶段', '最新方案', '开工时的方案']) assert.equal(await expanded(name), false)
    await close(page, panel, '工作计划')
    assert.deepEqual(calls, [])
    noOtherWrites(ctx)
  }, mobile))

test('task progress: narrow menu groups, editable full proposal, no writes when returning to discussion', () =>
  withWorkspaceFixture(
    async (ctx) => {
      const { page, a } = ctx
      Object.assign(a, discussion)
      const long = { ...proposal, text: proposal.text + '\n' + '⭐'.repeat(4001) + '保留末尾' }
      const { calls, requests } = await setup(ctx, () => ({ proposal: long, goal: { goal: null } }))
      const menu = await openSessionMenu(page)
      const group = commonSessionActions(menu)
      await button(group, '编辑常用操作').waitFor()
      const positions = await group
        .locator('button.menu-action:not(.terminal-summary)')
        .evaluateAll((nodes) =>
          nodes.map((button) => ({
            name: button.innerText.trim(),
            y: button.offsetTop,
            width: button.offsetWidth,
          })),
        )
      assert.deepEqual(
        positions.map((p) => p.name),
        ['工作计划', '任务目标', '子智能体', '复制终端恢复命令'],
      )
      assert.equal(positions[0].y, positions[1].y)
      assert.equal(positions[2].y, positions[3].y)
      assert.ok(positions[2].y > positions[0].y)
      assert.ok(positions.every((position) => Math.abs(position.width - positions[0].width) <= 1))
      const upper = sessionActionList(menu)
      const top = await upper.boundingBox()
      assert.ok(top.y + top.height <= (await group.boundingBox()).y + 1)
      await button(upper, '复制会话 ID').waitFor()
      await button(upper, '查找消息').waitFor()
      assert.equal(await button(upper, '任务进度').count(), 0)
      for (const { name } of positions) await button(upper, name).waitFor()
      await button(group, '工作计划').tap()
      const plan = page.getByRole('dialog', { name: '工作计划', exact: true })
      await plan.getByRole('heading', { name: '合成方案' }).waitFor()
      assert.equal(await page.locator('main.chat[inert]').count(), 0)
      await fits(plan)
      await button(plan, '创建目标').tap()
      const goal = page.getByRole('dialog', { name: '任务目标', exact: true })
      assert.equal(await goal.getAttribute('aria-modal'), 'true')
      assert.equal(await page.locator('main.chat[inert]').count(), 1)
      const input = goal.getByLabel('目标内容', { exact: true })
      const start = button(goal, '按计划创建目标并开始')
      assert.equal(await input.inputValue(), long.text)
      assert.ok(await start.isDisabled())
      await goal.getByText(/精简/).waitFor()
      await input.fill('更新后的验收条件')
      await goal.getByText('查看方案原文').tap()
      assert.ok((await goal.locator('.task-text').innerText()).endsWith('保留末尾'))
      await fits(goal)
      await button(goal, '继续讨论').tap()
      await goal.waitFor({ state: 'hidden' })
      assert.equal(await page.getByLabel('会话消息输入').inputValue(), draftText)
      assert.deepEqual(requests, ['plan', 'goal'])
      assert.deepEqual(calls, [])
      noOtherWrites(ctx)
    },
    { ...mobile, viewport: { width: 320, height: 568 } },
  ))

test('task progress: current stages, prior stages, adopted plan and an incoming revision stay distinct', () =>
  withWorkspaceFixture(async (ctx) => {
    const { page, a } = ctx
    Object.assign(a, discussion, {
      proposalPending: true,
      proposalRevision: null,
      status: 'active',
      activeTurnId: 'now',
    })
    const adopted = { ...proposal, revision: 'a'.repeat(64), text: '最初采用的方案' }
    const details = {
      proposal,
      proposalPending: true,
      adoptedProposal: adopted,
      plan: { turnId: 'now', steps: [{ step: '当前执行项', status: 'inProgress' }] },
      lastPlan: { turnId: 'past', steps: [{ step: '上轮执行项', status: 'inProgress' }] },
    }
    const { calls, requests } = await setup(ctx, () => details)
    const plan = await open(page, '工作计划')
    await plan.getByText(/正在整理新方案/).waitFor()
    assert.equal(await button(plan, '创建目标').count(), 0)
    await plan.getByText('上次方案').click()
    await plan.getByRole('heading', { name: '合成方案' }).waitFor()
    await plan.getByText('开工时的方案').click()
    await plan.getByText(adopted.text).waitFor()
    assert.ok(await plan.getByText('上轮执行项').isHidden())
    await plan.getByText('上次阶段', { exact: true }).click()
    const previous = plan.locator('li').filter({ hasText: '上轮执行项' })
    await previous.waitFor()
    assert.match(await previous.innerText(), /上次进行中/)
    assert.equal(await previous.getAttribute('aria-current'), null)
    assert.equal(await plan.locator('[aria-current=step]').count(), 1)
    assert.match(await plan.locator('[aria-current=step]').innerText(), /当前执行项/)
    await plan.getByText('已完成 0 / 1').waitFor()
    details.proposalPending = false
    details.proposal = { ...proposal, text: '更新后的完整方案', revision: 'e'.repeat(64) }
    // A newer turn may be visible before its own stage list arrives.
    Object.assign(a, {
      activeTurnId: 'next',
      proposalPending: false,
      proposalRevision: details.proposal.revision,
    })
    ctx.versions.east.revision++
    ctx.publish()
    await button(plan, '创建目标').waitFor({ timeout: 15000 })
    assert.equal(await plan.locator('[aria-current=step]').count(), 0)
    assert.equal(await plan.getByRole('progressbar').count(), 0)
    assert.equal(await plan.getByText('当前执行项').count(), 0)
    assert.equal(await plan.getByText('合成方案').count(), 0)
    assert.equal(await plan.getByText('更新后的完整方案').count(), 1)
    await close(page, plan, '工作计划')
    assert.ok(requests.length >= 2 && requests.every((section) => section === 'plan'))
    assert.deepEqual(calls, [])
    noOtherWrites(ctx)
  }, mobile))

test('task progress: unloaded history shows the last checklist without resuming or writing', () =>
  withWorkspaceFixture(async (ctx) => {
    const { page } = ctx
    let reads = 0
    await page.route('**/targets/west/threads/older-id/details*', async (route) => {
      assert.equal(route.request().method(), 'GET')
      assert.equal(new URL(route.request().url()).searchParams.get('section'), 'plan')
      reads++
      await route.fulfill({
        json: {
          targetId: 'west',
          epoch: ctx.versions.west.epoch,
          threadId: 'older-id',
          thread: { ...ctx.row('older-id', '历史项目'), attached: false, status: 'notLoaded' },
          lastPlan: { turnId: 'older', steps: [{ step: '上次检查记录', status: 'completed' }] },
          lastPlanConfirmedAt: Date.UTC(2026, 4, 24, 12),
        },
      })
    })
    await loginWorkspace(ctx)
    await button(page, '加载更多会话 · west').click()
    await ctx.sessionRow('历史项目').locator('.thread-row').click()
    await button(page, '恢复会话').waitFor()
    const menu = await openSessionMenu(page)
    await allSessionActions(menu)
    assert.equal(
      await menu.getByRole('button', { name: '任务目标', exact: true, includeHidden: true }).count(),
      0,
    )
    await button(commonSessionActions(menu), '工作计划').click()
    const panel = page.getByRole('dialog', { name: '工作计划', exact: true })
    await panel.getByText(/历史 · 上次确认.*2026/).waitFor()
    await panel.getByText('上次检查记录').waitFor()
    await panel.getByText('已完成 1 / 1').waitFor()
    await panel.getByRole('progressbar', { name: '上次已完成阶段' }).waitFor()
    assert.equal(
      await panel
        .getByRole('button', {
          name: /生成方案|更新方案|生成计划|更新计划|创建目标|创建或执行|任务目标|继续讨论|应用到原会话/,
        })
        .count(),
      0,
    )
    assert.equal(reads, 1)
    await fits(panel)
    noOtherWrites(ctx)
  }, mobile))

test('task progress: last confirmed checklist stays historical after reopening and never counts as live progress', () =>
  withWorkspaceFixture(async (ctx) => {
    const { page } = ctx
    const { requests } = await setup(ctx, () => ({
      lastPlan: { turnId: 'past', steps: [{ step: '仅供回顾的开发阶段', status: 'inProgress' }] },
      lastPlanConfirmedAt: Date.UTC(2026, 4, 24, 12),
    }))
    const panel = await open(page, '工作计划')
    await panel.getByText(/历史 · 上次确认.*2026/).waitFor()
    await checkOrderPosition(panel, '上次阶段')
    await panel.getByText('上次进行到阶段 1').waitFor()
    await panel.getByRole('progressbar', { name: '上次已完成阶段' }).waitFor()
    assert.equal(await panel.locator('[aria-current=step]').count(), 0)
    await panel.locator('li').getByText('仅供回顾的开发阶段').waitFor()
    await panel.getByText('上次进行中', { exact: true }).waitFor()
    await close(page, panel, '工作计划')
    const reopened = await open(page, '工作计划')
    await reopened.getByText(/历史 · 上次确认/).waitFor()
    await reopened.locator('li').getByText('仅供回顾的开发阶段').waitFor()
    assert.deepEqual(requests, ['plan', 'plan'])
    noOtherWrites(ctx)
  }, mobile))

for (const [order, expected] of [
  ['reverse', [5, 4, 3, 2, 1]],
  ['forward', [1, 2, 3, 4, 5]],
  ['unfinished', [3, 2, 5, 1, 4]],
]) {
  test('task progress: preserve stage identities for current and historical lists in ' + order, () =>
    withWorkspaceFixture(
      async (ctx) => {
        const { page, a } = ctx
        Object.assign(a, { status: 'active', activeTurnId: 'work' })
        const steps = ['completed', 'pending', 'inProgress', 'completed', 'pending'].map((status, i) => ({
          status,
          step: '本轮工作 ' + (i + 1),
        }))
        const { requests, calls } = await setup(ctx, () => ({
          plan: { turnId: 'work', steps },
          lastPlan: {
            turnId: 'past',
            steps: steps.map(({ status }, i) => ({ status, step: '上次工作 ' + (i + 1) })),
          },
        }))
        const panel = await open(page, '工作计划')
        await panel.getByText('当前阶段 3', { exact: true }).waitFor()
        await panel.getByText('已完成 2 / 5', { exact: true }).waitFor()
        assert.equal(await stageOrder(panel).inputValue(), order)
        await panel.getByText('上次阶段', { exact: true }).tap()
        for (const label of ['本轮', '上次']) {
          const list = panel.getByRole('list', { name: label + '阶段', exact: true })
          const row = list.locator('li').first()
          await row.locator('summary').tap()
          assert.ok(await row.locator('p').isHidden())
          assert.ok(await list.locator('li').nth(1).locator('p').isVisible())
          await row.locator('summary').tap()
          assert.ok(await row.locator('p').isVisible())
          assert.deepEqual(
            await list.locator('li strong').allTextContents(),
            expected.map((n) => '阶段 ' + n),
          )
          assert.deepEqual(
            await list.locator('li p').allTextContents(),
            expected.map((n) => label + '工作 ' + n),
          )
          assert.deepEqual(
            await list.locator('[aria-current=step] strong').allTextContents(),
            label === '本轮' ? ['阶段 3'] : [],
          )
        }
        assert.deepEqual(requests, ['plan'])
        assert.deepEqual(calls, [])
        noOtherWrites(ctx)
      },
      { ...mobile, personal: { revision: 1, settings: { planStageOrder: order } } },
    ),
  )
}

test('task progress: sort beside the stage heading, sync devices and reconcile conflicting preferences', async () => {
  const personal = { revision: 1, settings: { chatWidth: 64 } }
  async function show(ctx) {
    Object.assign(ctx.a, { status: 'active', activeTurnId: 'work' })
    const steps = ['completed', 'inProgress', 'pending'].map((status, i) => ({ status, step: '检查 ' + i }))
    await setup(ctx, () => ({ plan: { turnId: 'work', steps }, lastPlan: { turnId: 'past', steps } }))
    const panel = await open(ctx.page, '工作计划')
    await panel.getByText('当前阶段 2').waitFor()
    await checkOrderPosition(panel, '全部阶段')
    return panel
  }
  const first = (panel, name = '本轮阶段') => panel.getByRole('list', { name }).locator('li strong').first()
  const ready = (panel) => stageOrder(panel).and(panel.locator('select:enabled')).waitFor()
  await withWorkspaceFixture(
    async (desktop) => {
      const panel = await show(desktop)
      const order = stageOrder(panel)
      assert.equal(await order.inputValue(), 'reverse')
      assert.deepEqual(await order.locator('option').allTextContents(), ['倒序', '正序', '未完成优先'])
      await order.selectOption({ label: '正序' })
      await ready(panel)
      assert.equal(await first(panel).textContent(), '阶段 1')
      assert.equal(personal.settings.planStageOrder, 'forward')
      await withWorkspaceFixture(
        async (phone) => {
          const small = await show(phone)
          const sort = stageOrder(small)
          assert.equal(await sort.inputValue(), 'forward')
          const toggle = small.getByText('全部阶段', { exact: true })
          await toggle.tap()
          await small.getByText('上次阶段', { exact: true }).tap()
          await sort.selectOption({ label: '未完成优先' })
          await ready(small)
          assert.equal(await small.getByRole('list', { name: '本轮阶段' }).count(), 0)
          assert.equal(await first(small, '上次阶段').textContent(), '阶段 2')
          await toggle.tap()
          assert.equal(await first(small).textContent(), '阶段 2')
          assert.equal(personal.settings.planStageOrder, 'unfinished')
          assert.equal(personal.settings.chatWidth, 64)
          desktop.controls.eventSocket.send(
            JSON.stringify({ type: 'mutes.changed', schemaVersion: 2, revision: personal.revision }),
          )
          await first(panel).filter({ hasText: '阶段 2' }).waitFor()
          assert.equal(await order.inputValue(), 'unfinished')
          noOtherWrites(phone)
        },
        { ...narrow, personal },
      )

      // Another client writes before its event reaches the desktop. A conflict
      // must restore the server value, without replaying the stale edit.
      personal.settings.chatWidth = 88
      personal.revision++
      await order.selectOption('reverse')
      await desktop.page.getByText('阶段排序未能保存，请重试。').waitFor()
      assert.equal(await order.inputValue(), 'unfinished')
      assert.equal(await first(panel).textContent(), '阶段 2')
      assert.equal(personal.revision, 4)
      await order.selectOption('reverse')
      await ready(panel)
      assert.equal(await first(panel).textContent(), '阶段 3')
      assert.equal(personal.settings.chatWidth, 88)
      assert.equal(personal.revision, 5)
      noOtherWrites(desktop)
    },
    { personal },
  )
})

test('task progress: live stages require native completion even after a turn ends on a narrow phone', () =>
  withWorkspaceFixture(
    async (ctx) => {
      const { page, a } = ctx
      const steps = [
        { step: '核对输入', status: 'completed' },
        { step: '验证窄屏下的长名称 ' + 'example'.repeat(24), status: 'inProgress' },
        { step: '复核结果', status: 'pending' },
      ]
      Object.assign(a, { status: 'active', activeTurnId: 'work', planRevision: 'a'.repeat(64) })
      const { calls, requests } = await setup(ctx, () => ({
        plan: { turnId: 'work', steps },
        planConfirmedAt: Date.UTC(2026, 4, 24, 12),
      }))
      const panel = await open(page, '工作计划')
      const excerpt = panel.locator('.plan-excerpt summary')
      await excerpt.waitFor()
      const height = (await excerpt.boundingBox()).height
      await excerpt.tap()
      assert.ok((await excerpt.boundingBox()).height > height)
      await excerpt.tap()
      assert.equal((await excerpt.boundingBox()).height, height)
      const rows = panel.locator('ol[aria-label="本轮阶段"] > li')
      function update(patch) {
        Object.assign(a, patch)
        ctx.versions.east.revision++
        ctx.publish()
      }
      async function verify(done, running) {
        await panel.getByText(`已完成 ${done} / 3`, { exact: true }).waitFor({ timeout: 15000 })
        await panel.getByText(/最后更新.*2026/).waitFor()
        const percent = panel.getByText(Math.floor((done * 100) / 3) + '%', { exact: true })
        await percent.waitFor()
        assert.ok(
          await percent.evaluate((el) => {
            const range = document.createRange()
            range.selectNodeContents(el)
            return range.getClientRects().length === 1
          }),
        )
        assert.equal(await rows.count(), 3)
        for (let index = 0; index < steps.length; index++) {
          const row = rows.nth(steps.length - 1 - index)
          const text = await row.innerText()
          assert.ok(text.includes('阶段 ' + (index + 1)))
          assert.ok(text.includes(steps[index].step))
          assert.equal(text.includes('✓'), index < done)
          const status = index < done ? '已完成' : index > done ? '待开始' : running ? '进行中' : '上次进行中'
          assert.ok(text.includes(status))
          assert.equal(await row.getAttribute('aria-current'), running && index === done ? 'step' : null)
        }
        assert.equal(await panel.getByText('全部阶段已完成', { exact: true }).count(), done === 3 ? 1 : 0)
        await fits(panel)
      }
      await verify(1, true)
      steps[1].status = 'completed'
      steps[2].status = 'inProgress'
      update({ planRevision: 'b'.repeat(64) })
      await verify(2, true)
      // Ending the turn is not a native completion event for its last stage.
      update({ status: 'idle', activeTurnId: null })
      await rows.first().getByText('上次进行中').waitFor({ timeout: 15000 })
      await verify(2, false)
      steps[2].status = 'completed'
      update({ planRevision: 'c'.repeat(64) })
      await verify(3, false)
      await close(page, panel, '工作计划')
      assert.ok(requests.length >= 3 && requests.every((section) => section === 'plan'))
      assert.deepEqual(calls, [])
      noOtherWrites(ctx)
    },
    { ...mobile, viewport: { width: 320, height: 568 } },
  ))

test('task progress: incomplete or stale proposals cannot start, no replacement of an existing goal', () =>
  withWorkspaceFixture(async (ctx) => {
    const { page, a } = ctx
    Object.assign(a, discussion)
    const details = {
      proposal: { ...proposal, revision: null, truncated: true },
      goal: { goal: null },
    }
    const { calls } = await setup(ctx, () => details)
    const goal = await open(page, '任务目标')
    await goal.getByText(/当前处于 Plan 模式/).waitFor()
    assert.equal(await button(goal, '创建目标').count(), 0)
    await button(goal, '查看工作计划').click()
    const plan = page.getByRole('dialog', { name: '工作计划', exact: true })
    await plan.getByText(/方案内容已截断/).waitFor()
    assert.equal(await button(plan, '创建目标').count(), 0)
    details.proposal = { ...proposal, revision: 'c'.repeat(64) }
    await button(plan, '刷新').click()
    await plan.getByText(/方案版本待核对/).waitFor()
    assert.equal(await button(plan, '创建目标').count(), 0)
    details.proposal = proposal
    details.goal.goal = { status: 'complete', objective: '原有目标', updatedAt: 123 }
    await button(plan, '刷新').click()
    await button(plan, '创建目标').click()
    await goal.getByText('原有目标', { exact: true }).waitFor()
    assert.equal(await button(goal, '按计划创建目标并开始').count(), 0)
    assert.equal(await goal.getByLabel('目标内容').count(), 0)
    await button(goal, '编辑目标').waitFor()
    await close(page, goal, '任务目标')
    assert.deepEqual(calls, [])
    noOtherWrites(ctx)
  }, mobile))

async function openActiveGoal(ctx, freezeClock = false) {
  const { page, a } = ctx
  Object.assign(a, {
    status: 'active',
    activeTurnId: 'work',
    goalRevision: 3,
    tokenUsage: { total: { totalTokens: 9123 }, last: { totalTokens: 456 } },
  })
  const goal = {
    status: 'active',
    objective: '核对目标用量',
    updatedAt: 1,
    tokensUsed: 0,
    timeUsedSeconds: 0,
  }
  if (freezeClock) await page.clock.install()
  const { calls, requests } = await setup(ctx, () => ({ goal: { goal } }))
  if (freezeClock) await page.clock.pauseAt((await page.evaluate(() => Date.now())) + 2000)
  const panel = await open(page, '任务目标')
  await panel.getByText(/会话正在执行/).waitFor()
  return { panel, goal, calls, requests }
}

test('task progress: active goal time ticks locally, refresh calibrates usage and pause stops the clock', () =>
  withWorkspaceFixture(async (ctx) => {
    const { page } = ctx
    const { panel, goal, calls, requests } = await openActiveGoal(ctx, true)
    const usage = panel.locator('dd')
    assert.deepEqual(await usage.allTextContents(), ['0', '0s'])
    await page.clock.runFor(3100)
    assert.deepEqual(await usage.allTextContents(), ['0', '3s'])
    assert.deepEqual(requests, ['goal'])
    await button(panel, '刷新').click()
    await panel.getByText('正在处理…', { exact: true }).waitFor({ state: 'hidden' })
    await page.clock.runFor(1100)
    assert.deepEqual(await usage.allTextContents(), ['0', '4s'])
    assert.deepEqual(requests, ['goal', 'goal'])
    Object.assign(goal, { tokensUsed: 83, timeUsedSeconds: 17 })
    await button(panel, '刷新').click()
    await panel.getByText('83', { exact: true }).waitFor()
    assert.deepEqual(await usage.allTextContents(), ['83', '17s'])
    Object.assign(goal, { status: 'paused', updatedAt: 2, timeUsedSeconds: 18 })
    await button(panel, '刷新').click()
    await panel.getByText('已暂停', { exact: true }).waitFor()
    await page.clock.runFor(3100)
    assert.deepEqual(await usage.allTextContents(), ['83', '18s'])
    await page.clock.resume()
    await close(page, panel, '任务目标')
    assert.deepEqual(requests, ['goal', 'goal', 'goal', 'goal'])
    assert.deepEqual(calls, [])
    noOtherWrites(ctx)
  }, mobile))

test('task progress: ending a turn refreshes goal counters even without a goal revision change', () =>
  withWorkspaceFixture(async (ctx) => {
    const { page, a } = ctx
    const { panel, goal, calls, requests } = await openActiveGoal(ctx)
    Object.assign(goal, { status: 'complete', updatedAt: 2, tokensUsed: 75, timeUsedSeconds: 24 })
    Object.assign(a, { status: 'idle', activeTurnId: null })
    ctx.versions.east.revision++
    ctx.publish()
    await panel.getByText('已完成', { exact: true }).waitFor({ timeout: 15000 })
    assert.deepEqual(await panel.locator('dd').allTextContents(), ['75', '24s'])
    await close(page, panel, '任务目标')
    assert.deepEqual(requests, ['goal', 'goal'])
    assert.deepEqual(calls, [])
    noOtherWrites(ctx)
  }, mobile))

test('task progress: returning to the foreground after a turn ends keeps a goal edit untouched', () =>
  withWorkspaceFixture(async (ctx) => {
    const { page, a } = ctx
    const { panel, calls, requests } = await openActiveGoal(ctx)
    await button(panel, '编辑目标').click()
    const field = panel.getByLabel('目标内容', { exact: true })
    await field.fill('尚未提交的修订')
    const visibility = (state) =>
      page.evaluate((value) => {
        Object.defineProperty(document, 'visibilityState', { value, configurable: true })
        document.dispatchEvent(new Event('visibilitychange'))
      }, state)
    await visibility('hidden')
    Object.assign(a, { status: 'idle', activeTurnId: null })
    const control = page.waitForResponse(base + '/control')
    await visibility('visible')
    const response = await control
    assert.equal((await response.json()).thread.status, 'idle')
    await panel.getByRole('button', { name: '确认编辑目标', disabled: false }).waitFor()
    assert.equal(await field.inputValue(), '尚未提交的修订')
    await close(page, panel, '任务目标')
    assert.deepEqual(requests, ['goal'])
    assert.deepEqual(calls, [])
    noOtherWrites(ctx)
  }, mobile))

test('task progress: goal revisions refresh an open goal and preserve edits until explicit cancellation', () =>
  withWorkspaceFixture(async (ctx) => {
    const { page, a } = ctx
    a.goalRevision = 1
    const goal = { status: 'active', objective: '执行已确认的计划', updatedAt: 1 }
    const { calls, requests } = await setup(ctx, () => ({ goal: { goal }, adoptedProposal: proposal }))
    const target = await open(page, '任务目标')
    await target.getByText('已激活', { exact: true }).waitFor()
    await target.getByText('开工时的方案').tap()
    await target.getByRole('heading', { name: '合成方案' }).waitFor()
    assert.ok(await button(target, '查看工作计划').isVisible())
    function update(patch) {
      Object.assign(goal, patch, { updatedAt: ++a.goalRevision })
      ctx.versions.east.revision++
      ctx.publish()
    }
    update({ status: 'paused' })
    update({ tokensUsed: 16 })
    await target.getByText('已暂停', { exact: true }).waitFor({ timeout: 15000 })
    await target.getByText('16', { exact: true }).waitFor()
    assert.deepEqual(requests, ['goal', 'goal'])
    await button(target, '编辑目标').tap()
    const field = target.getByLabel('目标内容')
    await field.fill('用户正在编辑的目标')
    update({ objective: '其他客户端的新目标' })
    await target.getByText(/目标已变化/).waitFor({ timeout: 15000 })
    assert.equal(await field.inputValue(), '用户正在编辑的目标')
    assert.ok(await button(target, '确认编辑目标').isDisabled())
    assert.deepEqual(requests, ['goal', 'goal'])
    await button(target, '取消').tap()
    await target.getByText('其他客户端的新目标').waitFor()
    await close(page, target, '任务目标')
    assert.deepEqual(requests, ['goal', 'goal', 'goal'])
    assert.deepEqual(calls, [])
    noOtherWrites(ctx)
  }, mobile))

test('task progress: separate mobile dialogs isolate the scoped child, plan and explicit goal controls', () =>
  withWorkspaceFixture(async (ctx) => {
    const { page, a } = ctx
    Object.assign(a, { status: 'active', activeTurnId: 'test' })
    const { scope, calls, requests } = await setup(
      ctx,
      (writes) => ({
        children: {
          items: [{ id: 'sub', title: '合成检查员', role: 'reviewer', status: 'active' }],
          more: false,
        },
        goal: {
          goal:
            writes.at(-1)?.change === 'clear'
              ? null
              : {
                  objective: '检查发送操作',
                  updatedAt: 12 + writes.length,
                  revision: String(writes.length).padStart(64, 'a'),
                  status: writes.at(-1)?.change === 'pause' ? 'paused' : 'active',
                  timeUsedSeconds: 4,
                  tokensUsed: 90,
                  tokenBudget: 100,
                },
        },
        plan: {
          turnId: 'test',
          steps: [
            { step: '核对输出', status: 'completed' },
            { step: '验证并发', status: 'inProgress' },
          ],
        },
      }),
      true,
    )
    let reads = 0
    await page.route(base + '/children/sub/transcript?*', (route) => {
      reads++
      assert.equal(new URL(route.request().url()).searchParams.get('epoch'), scope.epoch)
      return route.fulfill({
        json: {
          ...scope,
          threadId: 'sub',
          nextCursor: null,
          turns: [
            {
              id: 'child-turn',
              status: 'completed',
              items: [{ type: 'agentMessage', id: 'reply', text: '子智能体已核验' }],
            },
          ],
        },
      })
    })
    const agents = await open(page, '子智能体')
    const agent = agents.getByRole('button', { name: /合成检查员/ })
    await agent.waitFor()
    assert.doesNotMatch(await agents.innerText(), /检查发送操作|验证并发/)
    assert.equal(reads, 0)
    await agent.click()
    await agents.getByText('子智能体已核验').waitFor()
    assert.equal(reads, 1)
    assert.equal(await agents.locator('textarea').count(), 0)
    assert.equal(await agents.getByRole('button', { name: changes }).count(), 0)
    await fits(agents)
    await button(agents, '返回子智能体').click()
    await agent.waitFor()
    await close(page, agents, '子智能体')
    assert.deepEqual(requests, ['children'])

    const plan = await open(page, '工作计划')
    await plan.getByText('已完成 1 / 2').waitFor()
    await plan.getByText('核对输出').waitFor()
    const current = plan.locator('[aria-current=step]')
    assert.equal(await current.count(), 1)
    assert.match(await current.innerText(), /验证并发/)
    assert.doesNotMatch(await plan.innerText(), /合成检查员|检查发送操作/)
    const toggle = plan.getByText('全部阶段', { exact: true })
    await toggle.click()
    await current.waitFor({ state: 'hidden' })
    await toggle.click()
    await current.waitFor()
    await close(page, plan, '工作计划')
    assert.deepEqual(requests, ['children', 'plan'])

    const goal = await open(page, '任务目标')
    await goal.getByText('检查发送操作', { exact: true }).waitFor()
    assert.deepEqual(await goal.locator('dt').allTextContents(), ['已用 Token', 'Token 预算', '累计用时'])
    assert.deepEqual(await goal.locator('dd').allTextContents(), ['90', '100', '4s'])
    assert.doesNotMatch(await goal.innerText(), /合成检查员|验证并发/)
    assert.deepEqual(requests, ['children', 'plan', 'goal'])
    await button(goal, '暂停目标').click()
    assert.equal(calls.length, 0)
    await button(goal, '确认暂停目标').click()
    await button(goal, '恢复目标').waitFor()
    assert.equal(calls.length, 1)
    assert.equal(calls[0].expectedUpdatedAt, 12)
    assert.equal(calls[0].expectedRevision, '0'.padStart(64, 'a'))
    assert.equal(calls[0].change, 'pause')
    await button(goal, '恢复目标').click()
    assert.equal(calls.length, 1)
    await button(goal, '确认恢复目标').click()
    await button(goal, '暂停目标').waitFor()
    assert.equal(calls.length, 2)
    assert.equal(calls[1].change, 'resume')
    assert.equal(calls[1].expectedUpdatedAt, 13)
    assert.equal(calls[1].expectedRevision, '1'.padStart(64, 'a'))
    await button(goal, '清除目标').click()
    await button(goal, '确认清除目标').waitFor()
    await goal.getByText(/保留对话记录.*重新创建/).waitFor()
    await button(goal, '取消').click()
    await button(goal, '清除目标').waitFor()
    assert.equal(calls.length, 2)
    await button(goal, '清除目标').click()
    assert.equal(calls.length, 2)
    await button(goal, '确认清除目标').click()
    await button(goal, '创建目标').waitFor()
    assert.equal(calls.length, 3)
    assert.equal(calls[2].change, 'clear')
    assert.equal(calls[2].expectedUpdatedAt, 14)
    await close(page, goal, '任务目标')
    assert.deepEqual(requests, ['children', 'plan', 'goal', 'goal', 'goal', 'goal'])
    assert.equal(reads, 1)
    noOtherWrites(ctx)
  }, mobile))

test('task progress: empty plan copies an example without sending, goal creation and editing require confirmation', () =>
  withWorkspaceFixture(async (ctx) => {
    const { page } = ctx
    const { calls, requests } = await setup(ctx, (writes) => ({
      children: { items: [], more: false },
      plan: null,
      goal: {
        goal: writes.length
          ? { objective: writes.at(-1).objective, status: 'active', updatedAt: 10 + writes.length }
          : null,
      },
    }))
    await page.evaluate(() => {
      window.examples = []
      Object.defineProperty(navigator, 'clipboard', {
        configurable: true,
        value: { writeText: async (text) => window.examples.push(text) },
      })
    })
    const plan = await open(page, '工作计划')
    await button(plan, '复制计划示例').click()
    await page.waitForFunction(() => window.examples.length > 0)
    const copied = await page.evaluate(() => window.examples)
    assert.equal(copied.length, 1)
    assert.match(copied[0], /计划/)
    await close(page, plan, '工作计划')
    assert.equal(calls.length, 0)
    noOtherWrites(ctx)

    const goal = await open(page, '任务目标')
    await button(goal, '创建目标').waitFor()
    assert.deepEqual(requests, ['plan', 'goal'])
    const input = goal.getByLabel('目标内容', { exact: true })
    await button(goal, '创建目标').click()
    assert.equal(await input.inputValue(), '')
    assert.ok(await button(goal, '确认创建目标').isDisabled())
    const example = button(goal, '填入示例')
    await example.click()
    assert.ok((await input.inputValue()).trim().length > 0)
    const full = '😀'.repeat(4000)
    await input.fill('  ' + full + '\u3000')
    await goal.getByText('4000 / 4000', { exact: true }).waitFor()
    assert.ok(await button(goal, '确认创建目标').isEnabled())
    await input.fill(full + '末')
    assert.ok((await input.inputValue()).endsWith('末'), 'Pasted objectives must not be silently clipped')
    assert.ok(await button(goal, '确认创建目标').isDisabled())
    await input.fill('  核对历史消息  ')
    if (await example.isVisible()) assert.ok(await example.isDisabled())
    assert.equal(await input.inputValue(), '  核对历史消息  ')
    assert.equal(calls.length, 0)
    await fits(goal)
    await button(goal, '确认创建目标').click()
    await goal.getByText('核对历史消息', { exact: true }).waitFor()
    assert.equal(calls.length, 1)
    assert.equal(calls[0].change, 'create')
    assert.equal(calls[0].objective, '核对历史消息')
    assert.ok(!('useAttachment' in calls[0]))
    assert.equal(calls[0].expectedUpdatedAt, undefined)
    assert.equal(calls[0].expectedRevision, undefined)
    await button(goal, '编辑目标').click()
    assert.equal(await input.inputValue(), '核对历史消息')
    await input.fill('核对最近两轮历史消息')
    assert.equal(calls.length, 1)
    await button(goal, '确认编辑目标').click()
    await goal.getByText('核对最近两轮历史消息', { exact: true }).waitFor()
    assert.equal(calls.length, 2)
    assert.equal(calls[1].change, 'edit')
    assert.equal(calls[1].expectedUpdatedAt, 11)
    assert.equal(calls[1].objective, '核对最近两轮历史消息')
    assert.ok(!('useAttachment' in calls[1]))
    await button(goal, '编辑目标').click()
    await input.fill('放弃修改')
    await close(page, goal, '任务目标')
    assert.equal(calls.length, 2)
    assert.deepEqual(requests, ['plan', 'goal', 'goal', 'goal'])
    noOtherWrites(ctx)
  }, mobile))

test('task progress: a confirmed attachment keeps the full editable goal and short edits stay inline', () =>
  withWorkspaceFixture(
    async (ctx) => {
      const { page } = ctx
      const { calls } = await setup(ctx, (writes) => {
        const last = writes.at(-1)
        return {
          goal: {
            attachmentSupported: true,
            goal: last
              ? {
                  objective: last.objective,
                  status: 'active',
                  updatedAt: writes.length,
                  attachment: last.useAttachment ? 'file' : null,
                }
              : null,
          },
        }
      })
      const panel = await open(page, '任务目标')
      await button(panel, '创建目标').tap()
      const input = panel.getByLabel('目标内容')
      const create = button(panel, '确认创建目标')
      const long = '😀'.repeat(4000) + '末'
      const maximum = '第一步\n' + '正文'.repeat(14996) + '验收完成'
      await input.fill(maximum + '尾')
      await panel.getByText('30001 / 30000').waitFor()
      assert.ok(await create.isDisabled())
      assert.equal(await input.inputValue(), maximum + '尾')
      await input.fill(long)
      await panel.getByText(/确认后，全文将保存到目标设备的 Codex 附件目录/).waitFor()
      assert.equal(await input.getAttribute('aria-invalid'), 'false')
      await fits(panel)
      assert.deepEqual(calls, [])
      await create.tap()
      await panel.getByText('预期结果 · 附件全文').waitFor()
      assert.equal(calls.length, 1)
      assert.equal(calls[0].useAttachment, true)
      assert.equal(calls[0].objective, long)
      await button(panel, '编辑目标').tap()
      assert.equal(await input.inputValue(), long)
      const edit = button(panel, '确认编辑目标')
      assert.ok(await edit.isDisabled())
      await input.fill(maximum)
      await panel.getByText('30000 / 30000').waitFor()
      assert.equal(calls.length, 1)
      await edit.tap()
      await button(panel, '编辑目标').tap()
      assert.equal(calls[1].expectedUpdatedAt, 1)
      assert.equal(calls[1].useAttachment, true)
      assert.equal(calls[1].objective, maximum)
      assert.equal(await input.inputValue(), maximum)
      await input.fill('字'.repeat(4000))
      assert.equal(await panel.getByText(/目标设备的 Codex 附件目录/).count(), 0)
      await edit.tap()
      await button(panel, '编辑目标').waitFor()
      assert.equal(calls.length, 3)
      assert.ok(!('useAttachment' in calls[2]))
      assert.equal(calls[2].objective, '字'.repeat(4000))
      await close(page, panel, '任务目标')
      noOtherWrites(ctx)
    },
    { ...mobile, viewport: { width: 320, height: 568 } },
  ))

test('task progress: an unreadable attachment permits pause and clear only', () =>
  withWorkspaceFixture(async (ctx) => {
    const { page } = ctx
    const { calls } = await setup(ctx, (writes) => ({
      goal: {
        attachmentSupported: true,
        goal:
          writes.length === 2
            ? null
            : {
                attachment: 'unavailable',
                objective: 'unverified-reference',
                status: writes.length ? 'paused' : 'active',
                updatedAt: 5 + writes.length,
              },
      },
    }))
    const panel = await open(page, '任务目标')
    for (const action of ['暂停目标', '清除目标']) {
      await panel.getByText(/目标附件暂时无法读取/).waitFor()
      assert.doesNotMatch(await panel.innerText(), /unverified-reference/)
      assert.equal(await panel.getByRole('button', { name: /编辑目标|恢复目标/ }).count(), 0)
      await button(panel, action).tap()
      await button(panel, '确认' + action).tap()
      await panel.getByText(action === '暂停目标' ? '已暂停' : '创建目标', { exact: true }).waitFor()
    }
    assert.deepEqual(
      calls.map((x) => x.change),
      ['pause', 'clear'],
    )
    for (const x of calls) assert.ok(!('objective' in x) && !('useAttachment' in x))
    await close(page, panel, '任务目标')
    noOtherWrites(ctx)
  }, mobile))

test('task progress: a rejected attachment receipt restores the original edit without replay', () =>
  withWorkspaceFixture(async (ctx) => {
    const { page } = ctx
    const { scope, calls } = await setup(ctx, () => ({ goal: { goal: null, attachmentSupported: true } }))
    const record = (state) => ({
      ...scope,
      action: 'goal',
      state,
      operationId: calls[0].operationId,
      reviewed: false,
      updatedAt: 4,
    })
    await page.route(base + '/goal', (route) => {
      calls.push(route.request().postDataJSON())
      return route.fulfill({ json: record('unknown') })
    })
    await page.route('**/targets/east/operations/*', (route) => route.fulfill({ json: record('rejected') }))
    const panel = await open(page, '任务目标')
    await button(panel, '创建目标').tap()
    const original = '  ' + '合成目标'.repeat(1001) + '原稿  '
    const field = panel.getByLabel('目标内容')
    await field.fill(original)
    await button(panel, '确认创建目标').tap()
    await panel.getByText(/结果待核对/).waitFor()
    assert.equal(await field.count(), 0)
    await button(panel, '核对结果').tap()
    await panel.getByText(/目标未保存，已保留草稿/).waitFor()
    assert.equal(await field.inputValue(), original)
    assert.equal(calls.length, 1)
    assert.equal(calls[0].objective, original.trim())
    assert.equal(calls[0].useAttachment, true)
    await close(page, panel, '任务目标')
    noOtherWrites(ctx)
  }, mobile))

test('task progress: unsupported and unversioned goals expose no mutation actions', () =>
  withWorkspaceFixture(async (ctx) => {
    const { page } = ctx
    let supported = false
    const { calls, requests } = await setup(ctx, () => ({
      children: { items: [], more: false },
      goal: supported ? { goal: { objective: '只读的旧目标', status: 'active' } } : null,
    }))
    for (const available of [false, true]) {
      supported = available
      const goal = await open(page, '任务目标')
      await goal.getByText(available ? '只读的旧目标' : /无法提供|不支持|暂不可用/).waitFor()
      assert.equal(await goal.getByRole('button', { name: changes }).count(), 0)
      assert.equal(await goal.getByLabel('目标内容').count(), 0)
      if (available) await goal.getByText(/无法核对目标版本/).waitFor()
      await close(page, goal, '任务目标')
    }
    assert.deepEqual(requests, ['goal', 'goal'])
    assert.deepEqual(calls, [])
    noOtherWrites(ctx)
  }, mobile))

test('task progress: long objectives keep mobile controls visible and expand without requesting another page', () =>
  withWorkspaceFixture(
    async (ctx) => {
      const { page } = ctx
      const objective = '长目标和验收要求。'.repeat(300)
      const { calls, requests } = await setup(ctx, () => ({
        goal: { goal: { objective, status: 'active', updatedAt: 1, tokensUsed: 100, tokenBudget: 200 } },
      }))
      const goal = await open(page, '任务目标')
      const toggle = button(goal, '展开完整目标')
      await toggle.waitFor()
      const bounds = await button(goal, '暂停目标').boundingBox()
      assert.ok(bounds.y > 0 && bounds.y + bounds.height <= 568)
      assert.doesNotMatch(await goal.innerText(), /50\s*%/)
      const text = goal.getByText(objective, { exact: true })
      const height = await text.evaluate((el) => el.clientHeight)
      await toggle.click()
      assert.ok((await text.evaluate((el) => el.clientHeight)) > height)
      await button(goal, '收起目标').click()
      await toggle.waitFor()
      await fits(goal)
      await close(page, goal, '任务目标')
      assert.deepEqual(calls, [])
      assert.deepEqual(requests, ['goal'])
      noOtherWrites(ctx)
    },
    { viewport: { width: 320, height: 568 }, hasTouch: true },
  ))

for (const denial of [403, 404]) {
  test('task progress: child pagination retries the same cursor after 503 and clears on ' + denial, () =>
    withWorkspaceFixture(async (ctx) => {
      const { page } = ctx
      const { scope, requests, calls } = await setup(ctx, () => ({
        children: {
          items: [
            { id: 'first', title: '第一位检查员', status: 'active' },
            { id: 'second', title: '第二位检查员', status: 'idle' },
          ],
          more: false,
        },
      }))
      const reads = []
      await page.route('**/targets/*/threads/*/children/*/transcript?*', (route) => {
        const request = route.request()
        const url = new URL(request.url())
        const child = url.pathname.split('/').at(-2)
        assert.equal(request.method(), 'GET')
        assert.equal(url.pathname, '/api/v2/targets/east/threads/shared/children/' + child + '/transcript')
        assert.equal(url.searchParams.get('epoch'), scope.epoch)
        const cursor = url.searchParams.get('cursor')
        reads.push([child, cursor])
        if (reads.length === 2)
          return route.fulfill({
            status: 503,
            json: { code: 'TARGET_READ_UNAVAILABLE', detail: '合成分页故障' },
          })
        if (cursor === 'oldest') return route.fulfill({ status: denial, json: { detail: '不可访问' } })
        const text = child === 'second' ? '其他子任务正文' : cursor ? '上一页正文' : '子任务最近正文'
        const id = cursor ?? 'recent'
        return route.fulfill({
          json: {
            ...scope,
            threadId: child,
            nextCursor: child === 'second' ? null : cursor ? 'oldest' : 'older',
            turns: [{ id, status: 'completed', items: [{ id, type: 'agentMessage', text }] }],
          },
        })
      })
      const panel = await open(page, '子智能体')
      await panel.getByRole('button', { name: /第一位检查员/ }).click()
      const latest = panel.getByText('子任务最近正文', { exact: true })
      const earlier = panel.getByText('上一页正文', { exact: true })
      const older = button(panel, '加载更早消息')
      const alert = panel.getByRole('alert')
      await latest.waitFor()
      await older.click()
      await alert.waitFor()
      assert.ok(await latest.isVisible())
      assert.equal(reads.length, 2)
      await older.click()
      await earlier.waitFor()
      await alert.waitFor({ state: 'hidden' })
      assert.equal(await latest.count(), 1)
      assert.equal(await earlier.count(), 1)
      assert.match(await panel.innerText(), /上一页正文.*子任务最近正文/s)
      await older.click()
      await alert.waitFor()
      assert.equal(await latest.count(), 0)
      assert.equal(await earlier.count(), 0)
      assert.equal(await older.count(), 0)
      await button(panel, '返回子智能体').click()
      await panel.getByRole('button', { name: /第二位检查员/ }).click()
      await panel.getByText('其他子任务正文').waitFor()
      assert.doesNotMatch(await panel.innerText(), /上一页正文|子任务最近正文/)
      assert.deepEqual(reads, [
        ['first', null],
        ['first', 'older'],
        ['first', 'older'],
        ['first', 'oldest'],
        ['second', null],
      ])
      assert.ok(requests.every((section) => section === 'children'))
      assert.deepEqual(calls, [])
      await close(page, panel, '子智能体')
      noOtherWrites(ctx)
    }, mobile),
  )
}

test('task progress: unknown goal result is verified by original operation ID without replaying the patch', () =>
  withWorkspaceFixture(async (ctx) => {
    const { page } = ctx
    const checks = []
    const { scope, calls, requests } = await setup(ctx, () => ({
      goal: {
        goal: checks.length ? { objective: '核对后的目标', updatedAt: 14, status: 'active' } : null,
      },
    }))
    const record = (state) => ({
      ...scope,
      action: 'goal',
      state,
      operationId: calls[0].operationId,
      reviewed: false,
      updatedAt: 4,
    })
    await page.route(base + '/goal', (route) => {
      assert.equal(route.request().method(), 'PATCH')
      calls.push(route.request().postDataJSON())
      return route.fulfill({ json: record('unknown') })
    })
    await page.route('**/targets/*/operations/*', (route) => {
      const request = route.request()
      checks.push([request.method(), new URL(request.url()).pathname])
      return route.fulfill({ json: record('confirmed') })
    })
    const goal = await open(page, '任务目标')
    await button(goal, '创建目标').click()
    await goal.getByLabel('目标内容').fill('核对后的目标')
    await button(goal, '确认创建目标').click()
    const pending = goal.getByText(/结果待核对/)
    await pending.waitFor()
    assert.equal(calls.length, 1)
    assert.equal(calls[0].change, 'create')
    assert.ok(calls[0].operationId)
    assert.equal(await goal.getByRole('button', { name: changes }).count(), 0)
    assert.equal(await goal.getByLabel('目标内容').count(), 0)
    assert.deepEqual(checks, [])
    assert.deepEqual(requests, ['goal'])
    await button(goal, '核对结果').click()
    await goal.getByText('核对后的目标', { exact: true }).waitFor()
    await pending.waitFor({ state: 'hidden' })
    assert.deepEqual(checks, [['GET', '/api/v2/targets/east/operations/' + calls[0].operationId]])
    assert.deepEqual(requests, ['goal', 'goal'])
    await button(goal, '编辑目标').click()
    assert.equal(await goal.getByLabel('目标内容').inputValue(), '核对后的目标')
    await button(goal, '取消').click()
    await close(page, goal, '任务目标')
    assert.equal(calls.length, 1)
    noOtherWrites(ctx)
  }, mobile))

test('task progress: mobile child history expands on demand, persists on return and resets on reopen', () =>
  withWorkspaceFixture(async (ctx) => {
    const { page } = ctx
    const running = { id: 'running', title: '执行检查员', status: 'active' }
    const { scope, requests, calls } = await setup(ctx, () => ({
      children: {
        items: [
          { id: 'old-a', title: '历史甲检查员', status: 'notLoaded' },
          { id: 'idle', title: '空闲检查员', status: 'idle' },
          { id: 'error', title: '异常检查员', status: 'systemError' },
          { id: 'unknown', title: '待核实检查员', status: null },
          running,
          { id: 'old-b', title: '历史乙检查员', status: 'notLoaded' },
        ],
        more: false,
      },
    }))
    const reads = []
    await page.route('**/targets/*/threads/*/children/*/transcript*', (route) => {
      const request = route.request()
      const url = new URL(request.url())
      reads.push([
        request.method(),
        url.pathname,
        url.searchParams.get('epoch'),
        url.searchParams.get('cursor'),
      ])
      return route.fulfill({
        json: {
          ...scope,
          threadId: 'old-b',
          nextCursor: null,
          turns: [
            {
              id: 'child-turn',
              status: 'completed',
              items: [{ type: 'agentMessage', id: 'reply', text: '历史乙的只读正文' }],
            },
          ],
        },
      })
    })
    const agents = await open(page, '子智能体')
    const summary = agents.locator('details > summary')
    const history = agents.locator('details')
    const row = (title) => agents.getByRole('button', { name: new RegExp(title) })
    const collapsed = async () => {
      await agents.getByText('当前智能体 · 4', { exact: true }).waitFor()
      await agents.getByText('1 个活跃', { exact: true }).waitFor()
      await summary.filter({ hasText: /历史记录\s*·\s*2/ }).waitFor()
      assert.equal(await history.evaluate((el) => el.open), false)
      assert.equal(await row('历史[甲乙]检查员').count(), 0)
      assert.equal(await row('检查员').count(), 4)
      assert.match(await row('检查员').first().innerText(), /执行检查员/)
      for (const name of ['空闲检查员', '异常检查员', '待核实检查员']) assert.ok(await row(name).isVisible())
      await fits(agents)
    }
    await collapsed()
    await summary.tap()
    await row('历史甲检查员').waitFor()
    await row('历史乙检查员').waitFor()
    assert.equal(await history.getByRole('button', { name: /检查员/ }).count(), 2)
    assert.deepEqual(reads, [])
    await row('历史乙检查员').tap()
    await agents.getByText('历史乙的只读正文', { exact: true }).waitFor()
    await agents.getByText('只读对话', { exact: true }).waitFor()
    assert.equal(await agents.locator('textarea, [contenteditable=true]').count(), 0)
    assert.equal(await agents.getByRole('button', { name: changes }).count(), 0)
    const expected = [
      ['GET', '/api/v2/targets/east/threads/shared/children/old-b/transcript', scope.epoch, null],
    ]
    assert.deepEqual(reads, expected)
    await button(agents, '返回子智能体').tap()
    await row('历史乙检查员').waitFor()
    assert.equal(await history.evaluate((el) => el.open), true)
    await close(page, agents, '子智能体')

    await open(page, '子智能体')
    await collapsed()
    running.status = 'notLoaded'
    await button(agents, '刷新').tap()
    await agents.getByText('当前智能体 · 3', { exact: true }).waitFor()
    await agents.getByText('0 个活跃', { exact: true }).waitFor()
    await summary.filter({ hasText: /历史记录\s*·\s*3/ }).waitFor()
    assert.equal(await history.evaluate((el) => el.open), false)
    assert.equal(await row('执行检查员').count(), 0)
    assert.equal(await row('检查员').count(), 3)
    await summary.tap()
    await history.getByRole('button', { name: /执行检查员/ }).waitFor()
    assert.equal(await history.getByRole('button', { name: /检查员/ }).count(), 3)
    await close(page, agents, '子智能体')
    assert.deepEqual(requests, ['children', 'children', 'children'])
    assert.deepEqual(reads, expected)
    assert.deepEqual(calls, [])
    noOtherWrites(ctx)
  }, mobile))
function delayGoal(ctx, status = 200) {
  const started = Promise.withResolvers()
  const release = Promise.withResolvers()
  const { a, versions, page } = ctx
  const json = {
    targetId: 'east',
    epoch: versions.east.epoch,
    threadId: 'shared',
    thread: { ...a },
    goal: {
      goal: { status: 'active', objective: '核对目标用量', updatedAt: 1, tokensUsed: 0, timeUsedSeconds: 0 },
    },
  }
  return page
    .route(
      base + '/details*',
      async (route) => {
        started.resolve()
        await release.promise
        await route.fulfill({ status, json })
      },
      { times: 1 },
    )
    .then(() => ({ started: started.promise, release: release.resolve }))
}

test('task progress: foregrounding before the first goal response defers a usage check', () =>
  withWorkspaceFixture(async (ctx) => {
    const { page, a } = ctx
    Object.assign(a, { status: 'active', activeTurnId: 'work', goalRevision: 3 })
    const goal = {
      status: 'active',
      objective: '核对目标用量',
      updatedAt: 1,
      tokensUsed: 350,
      timeUsedSeconds: 22,
    }
    const { calls, requests } = await setup(ctx, () => ({ goal: { goal } }))
    const delayed = await delayGoal(ctx)
    const panel = await open(page, '任务目标')
    try {
      await delayed.started
      await page.evaluate(() => document.dispatchEvent(new Event('visibilitychange')))
    } finally {
      delayed.release()
    }
    await panel.getByText('350', { exact: true }).waitFor({ timeout: 4000 })
    await close(page, panel, '任务目标')
    assert.deepEqual(requests, ['goal'])
    assert.deepEqual(calls, [])
    noOtherWrites(ctx)
  }, mobile))

test('task progress: editing during a quiet goal read protects the draft and retries on cancel', () =>
  withWorkspaceFixture(async (ctx) => {
    const { page } = ctx
    const { panel, goal, calls, requests } = await openActiveGoal(ctx)
    const delayed = await delayGoal(ctx, 409)
    try {
      await page.evaluate(() => document.dispatchEvent(new Event('visibilitychange')))
      await delayed.started
      await button(panel, '编辑目标').click()
      await panel.getByLabel('目标内容', { exact: true }).fill('保留这次修改')
      Object.assign(goal, { status: 'complete', tokensUsed: 168, timeUsedSeconds: 18 })
    } finally {
      delayed.release()
    }
    await page.waitForTimeout(200)
    assert.equal(
      await panel.getByLabel('目标内容', { exact: true }).inputValue({ timeout: 1500 }),
      '保留这次修改',
    )
    await button(panel, '取消').click()
    await panel.getByText('168', { exact: true }).waitFor({ timeout: 4000 })
    await close(page, panel, '任务目标')
    assert.deepEqual(requests, ['goal', 'goal'])
    assert.deepEqual(calls, [])
    noOtherWrites(ctx)
  }, mobile))
test('task progress: redrafting an idle goal copies full text, restores or cancels, and only confirms one edit', () =>
  withWorkspaceFixture(async (ctx) => {
    const { page } = ctx
    const original = '核对原先要求\n' + '内容'.repeat(2001) + '验收条件'
    const revision = 'e'.repeat(64)
    const { calls } = await setup(ctx, (writes) => ({
      goal: {
        attachmentSupported: true,
        goal: {
          status: 'active',
          revision,
          updatedAt: 31,
          objective: writes.at(-1)?.objective ?? original,
          attachment: writes.length ? null : 'file',
          tokensUsed: 0,
          timeUsedSeconds: 1,
        },
      },
    }))
    const panel = await open(page, '任务目标')
    const revise = button(panel, '重新制定目标')
    const field = panel.getByLabel('目标内容', { exact: true })
    const replace = button(panel, '确认替换目标')
    await revise.tap()
    assert.equal(await field.inputValue(), original)
    assert.ok(await replace.isDisabled())
    await field.fill('新草稿')
    await panel.getByText('查看原目标', { exact: true }).tap()
    assert.equal(await panel.locator('details[open] .task-text').textContent(), original)
    await panel.getByText('查看原目标', { exact: true }).tap()
    await button(panel, '还原原文').tap()
    assert.equal(await field.inputValue(), original)
    await field.fill('准备放弃的修改')
    await button(panel, '取消').tap()
    await revise.tap()
    assert.equal(await field.inputValue(), original)
    await field.fill('替换后保留验收条件')
    await fits(panel)
    assert.deepEqual(calls, [])
    await replace.tap()
    await panel.getByText('替换后保留验收条件', { exact: true }).waitFor()
    assert.deepEqual(
      calls.map((c) => [c.change, c.objective, c.expectedUpdatedAt, c.expectedRevision]),
      [['edit', '替换后保留验收条件', 31, revision]],
    )
    assert.ok(!('creationMode' in calls[0]) && !('useAttachment' in calls[0]))
    assert.equal(calls[0].replaceIfIdle, true)
    await close(page, panel, '任务目标')
    noOtherWrites(ctx)
  }, mobile))

test('task progress: a new turn before replacement blocks the write and preserves the revised goal', () =>
  withWorkspaceFixture(async (ctx) => {
    const { page, a } = ctx
    const { calls } = await setup(ctx, () => ({
      goal: { goal: { status: 'active', revision: 'f'.repeat(64), updatedAt: 9, objective: '保留原文' } },
    }))
    const panel = await open(page, '任务目标')
    await button(panel, '重新制定目标').click()
    const field = panel.getByLabel('目标内容')
    await field.fill('等待我确认替换')
    Object.assign(a, { status: 'active', activeTurnId: 'another-turn' })
    await button(panel, '确认替换目标').click()
    await panel
      .getByText(/会话或目标状态已变化|会话状态已变化/)
      .first()
      .waitFor()
    assert.equal(await field.inputValue(), '等待我确认替换')
    await button(panel, '取消').click()
    await panel.getByText('保留原文', { exact: true }).waitFor()
    assert.deepEqual(calls, [])
    noOtherWrites(ctx)
  }, mobile))

test('task progress: a paused goal panel rechecks a peer resume on foreground without a revision event', () =>
  withWorkspaceFixture(async (ctx) => {
    const { page } = ctx
    const goal = { status: 'paused', updatedAt: 5, objective: '保持会话', tokensUsed: 20, timeUsedSeconds: 5 }
    const { calls, requests } = await setup(ctx, () => ({ goal: { goal } }))
    const panel = await open(page, '任务目标')
    await panel.getByText('已暂停', { exact: true }).waitFor()
    Object.assign(goal, { status: 'active', updatedAt: 6, tokensUsed: 42, timeUsedSeconds: 7 })
    await page.evaluate(() => document.dispatchEvent(new Event('visibilitychange')))
    await panel.getByText('已激活', { exact: true }).waitFor()
    assert.equal(await panel.locator('dd').first().textContent(), '42')
    assert.deepEqual(requests, ['goal', 'goal'])
    assert.deepEqual(calls, [])
    noOtherWrites(ctx)
  }, mobile))

test('task progress: a 500-stage plan survives a transient refresh failure and disappears on access denial', () =>
  withWorkspaceFixture(async (ctx) => {
    const { page, a } = ctx
    Object.assign(a, { status: 'active', activeTurnId: 'work' })
    const steps = Array.from({ length: 500 }, (_, i) => ({
      step: i === 499 ? '长'.repeat(4096) : '核对阶段 ' + (i + 1),
      status: i === 499 ? 'inProgress' : 'completed',
    }))
    await setup(ctx, () => ({ plan: { turnId: 'work', steps } }))
    const panel = await open(page, '工作计划')
    const count = panel.getByText('已完成 499 / 500')
    await count.waitFor()
    await fits(panel)
    const regenerate = await button(panel, '重新生成计划').boundingBox()
    const settings = await panel.getByText('计划工具设置', { exact: true }).boundingBox()
    assert.ok(regenerate && settings && Math.abs(regenerate.y - settings.y) < 5)
    assert.equal(await panel.locator('ol[aria-label="本轮阶段"] > li').count(), 500)
    const refresh = button(panel, '刷新')
    let denied = false
    await page.route(base + '/details?*', (route) =>
      route.fulfill(
        denied
          ? { status: 404, json: { detail: '不可访问' } }
          : { status: 503, json: { code: 'TARGET_READ_UNAVAILABLE', detail: '暂时无法读取' } },
      ),
    )
    await refresh.tap()
    await panel.getByRole('alert').waitFor()
    assert.ok(await count.isVisible())
    denied = true
    await refresh.tap()
    await count.waitFor({ state: 'detached' })
    assert.equal(await panel.getByText('核对阶段 1', { exact: true }).count(), 0)
    assert.deepEqual(ctx.commandWrites, [])
  }, narrow))

test('INT-028: quiet goal reads preserve failed preflight until an explicit successful refresh', () =>
  withWorkspaceFixture(async (ctx) => {
    const { page } = ctx
    const { panel, goal, calls, requests } = await openActiveGoal(ctx)
    const message = '合成目标读取故障'
    const error = panel.getByRole('alert').filter({ hasText: message })
    const reject = (route) => route.fulfill({ status: 403, json: { detail: message } })
    const restored = () =>
      page.evaluate(() => window.dispatchEvent(new Event('codex-rc:read-connection-restored')))
    await page.route(base + '/details*', reject, { times: 1 })
    await restored()
    await error.waitFor()
    assert.equal(await panel.locator('dd').count(), 0)
    goal.tokensUsed = 57
    await restored()
    await panel.getByText('57', { exact: true }).waitFor()
    assert.equal(await error.count(), 0)
    await button(panel, '暂停目标').click()
    await page.route(base + '/control', reject, { times: 1 })
    await button(panel, '确认暂停目标').click()
    await error.waitFor()
    await button(panel, '取消').click()
    goal.tokensUsed = 81
    await restored()
    await panel.getByText('81', { exact: true }).waitFor()
    assert.ok(await error.isVisible())
    await page.route(
      base + '/details*',
      (route) => route.fulfill({ status: 403, json: { detail: '本次刷新失败' } }),
      { times: 1 },
    )
    await button(panel, '刷新').click()
    await panel.getByText('本次刷新失败').waitFor()
    goal.tokensUsed = 86
    await restored()
    await panel.getByText('86', { exact: true }).waitFor()
    assert.ok(await error.isVisible())
    goal.tokensUsed = 93
    await button(panel, '刷新').click()
    await panel.getByText('93', { exact: true }).waitFor()
    assert.equal(await error.count(), 0)
    assert.deepEqual(requests, Array(5).fill('goal'))
    assert.deepEqual(calls, [])
    let writes = 0
    await page.route(base + '/goal', (route) => {
      writes++
      return route.fulfill({
        json: {
          targetId: 'east',
          threadId: 'shared',
          epoch: ctx.versions.east.epoch,
          action: 'goal',
          state: 'rejected',
          operationId: route.request().postDataJSON().operationId,
          reviewed: false,
          updatedAt: 4,
        },
      })
    })
    await button(panel, '暂停目标').click()
    await button(panel, '确认暂停目标').click()
    const rejection = panel.getByText(/目标操作未执行/)
    await rejection.waitFor()
    goal.tokensUsed = 97
    await button(panel, '刷新').click()
    await panel.getByText('97', { exact: true }).waitFor()
    assert.ok(await rejection.isVisible())
    assert.equal(writes, 1)
    noOtherWrites(ctx)
  }, mobile))

test('plan window: keyboard movement and resizing are local to the focused desktop window', () =>
  withWorkspaceFixture(async (ctx) => {
    const { page } = ctx
    const { calls } = await setup(ctx, () => ({
      plan: { turnId: 'plan-turn', steps: [{ step: '键盘操作', status: 'pending' }] },
    }))
    const toggle = button(page.locator('.chat-header'), '工作计划')
    const plan = page.getByRole('dialog', { name: '工作计划', exact: true })
    const box = () => plan.evaluate((el) => [el.offsetLeft, el.offsetTop, el.offsetWidth, el.offsetHeight])
    const saved = () => page.evaluate(() => JSON.parse(localStorage.getItem('rc.planSize')))
    await toggle.click()
    await plan.focus()
    const initial = await box()
    for (const [key, x, y, w, h] of [
      ['ArrowLeft', -24, 0, 0, 0],
      ['ArrowUp', 0, -24, 0, 0],
      ['ArrowRight', 24, 0, 0, 0],
      ['ArrowDown', 0, 24, 0, 0],
      ['Shift+ArrowLeft', -24, 0, 24, 0],
      ['Shift+ArrowDown', 0, 0, 0, 24],
      ['Shift+ArrowRight', 24, 0, -24, 0],
      ['Shift+ArrowUp', 0, 0, 0, -24],
    ]) {
      const before = await box()
      await page.keyboard.press(key)
      const after = await box()
      assert.deepEqual(
        after.map((n, i) => n - before[i]),
        [x, y, w, h],
      )
      assert.deepEqual(await saved(), w || h ? after.slice(2) : null)
      assert.ok(await plan.evaluate((el) => document.activeElement === el && !window.scrollY))
    }
    await page.keyboard.press('Shift+ArrowLeft')
    const changed = await box()
    await page.keyboard.press('Escape')
    await plan.waitFor({ state: 'detached' })
    await toggle.click()
    await plan.focus()
    assert.deepEqual((await box()).slice(2), changed.slice(2))
    const order = stageOrder(plan)
    await order.focus()
    assert.ok(
      await order.evaluate((el) =>
        el.dispatchEvent(new KeyboardEvent('keydown', { key: 'Home', bubbles: true, cancelable: true })),
      ),
    )
    assert.deepEqual((await box()).slice(2), changed.slice(2))
    await plan.focus()
    await page.keyboard.press('Home')
    assert.deepEqual(await box(), initial)
    assert.equal(await saved(), null)
    await page.keyboard.press('ArrowRight')
    assert.deepEqual(await box(), initial)
    assert.deepEqual(calls, [])
    noOtherWrites(ctx)
  }))
