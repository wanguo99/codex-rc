import assert from 'node:assert/strict'
import test from 'node:test'
import { withWorkspaceFixture } from './fixture.mjs'
import { loginWorkspace } from './login.mjs'
import { openSessionMenu } from '../session-inspection.mjs'

const mobile = { viewport: { width: 375, height: 667 }, hasTouch: true }
const sections = ['子智能体', '任务目标', '工作计划']
const draftText = '保留未发送草稿'
const base = '**/targets/east/threads/shared'
const button = (root, name) => root.getByRole('button', { name, exact: true })
const changes = /创建目标|编辑目标|暂停目标|恢复目标|清除目标/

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
  for (const section of sections) await button(menu, section).waitFor()
  assert.equal(await button(menu, '任务进度').count(), 0)
  await fits(menu)
  await button(menu, name).click()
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

test('task progress: separate mobile dialogs isolate the scoped child, plan and explicit goal controls', () =>
  withWorkspaceFixture(async (ctx) => {
    const { page } = ctx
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
    const toggle = plan.locator('details summary')
    await toggle.click()
    await current.waitFor({ state: 'hidden' })
    await toggle.click()
    await current.waitFor()
    await close(page, plan, '工作计划')
    assert.deepEqual(requests, ['children', 'plan'])

    const goal = await open(page, '任务目标')
    await goal.getByText('检查发送操作', { exact: true }).waitFor()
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
    await button(goal, '编辑目标').click()
    await input.fill('放弃修改')
    await close(page, goal, '任务目标')
    assert.equal(calls.length, 2)
    assert.deepEqual(requests, ['plan', 'goal', 'goal', 'goal'])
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
