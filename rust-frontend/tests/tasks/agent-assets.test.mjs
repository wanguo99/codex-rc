import assert from 'node:assert/strict'
import { test } from 'node:test'
import { commonSessionActions, openSessionMenu } from '../session-inspection.mjs'
import { withWorkspaceFixture } from '../workspace/fixture.mjs'
import { loginWorkspace } from '../workspace/login.mjs'

const bundle = /\/assets\/AgentDetails-[^/]+\.js$/
const button = (root, name) => root.getByRole('button', { name, exact: true })
async function taskFixture(ctx, asset) {
  const { page, sessionRow, a, versions } = ctx
  page.setDefaultTimeout(9000)
  ctx.updateAttention(false, undefined, false)
  const requests = [],
    modules = []
  await page.route(bundle, async (route) => {
    modules.push(route.request().method())
    await asset(route)
  })
  await page.route('**/targets/east/threads/shared/details*', (route) => {
    const request = route.request()
    const section = new URL(request.url()).searchParams.get('section')
    requests.push([request.method(), section])
    return route.fulfill({
      json: {
        targetId: 'east',
        epoch: versions.east.epoch,
        threadId: 'shared',
        thread: a,
        children: { items: [{ id: 'sub', title: '隔离观察员', status: 'active' }], more: false },
        goal: { goal: null },
      },
    })
  })
  await loginWorkspace(ctx)
  await sessionRow('项目 A').locator('.thread-row').click()
  await page.getByLabel('会话消息输入').fill('保留草稿')
  async function open(name) {
    const menu = commonSessionActions(await openSessionMenu(page))
    await button(menu, name).click()
    const dialog = page.getByRole('dialog', { name, exact: true })
    await dialog.getByRole('heading', { name, exact: true }).waitFor()
    return dialog
  }
  return { open, requests, modules }
}

test('W19-043/044/045/058 only the first child view loads its code, alongside a single details request', () =>
  withWorkspaceFixture(async (ctx) => {
    const gate = Promise.withResolvers()
    const { page } = ctx
    try {
      const { open, requests, modules } = await taskFixture(ctx, async (route) => {
        await gate.promise
        await route.fallback()
      })
      for (const [name, content] of [
        ['工作计划', '还没有方案'],
        ['任务目标', '希望 Codex 达成什么结果？'],
      ]) {
        const view = await open(name)
        await view.getByText(content, { exact: true }).waitFor()
        await button(view, '关闭' + name).click()
        await view.waitFor({ state: 'hidden' })
      }
      assert.deepEqual(modules, [])
      const loading = page.waitForRequest(bundle)
      const view = await open('子智能体')
      await loading
      await view.getByText('正在加载子智能体视图…').waitFor()
      assert.deepEqual(modules, ['GET'])
      assert.deepEqual(requests, [
        ['GET', 'plan'],
        ['GET', 'goal'],
        ['GET', 'children'],
      ])
      gate.resolve()
      await view.getByText('隔离观察员').waitFor()
      await button(view, '关闭子智能体').click()
      await view.waitFor({ state: 'hidden' })
      const again = await open('子智能体')
      await again.getByText('隔离观察员').waitFor()
      assert.deepEqual(modules, ['GET'])
      assert.deepEqual(requests.slice(2), [
        ['GET', 'children'],
        ['GET', 'children'],
      ])
      assert.equal(await page.getByLabel('会话消息输入').inputValue(), '保留草稿')
    } finally {
      gate.resolve()
    }
  }))

test('W19-045/050/058 failed child code reports recovery and preserves chat without a write', () =>
  withWorkspaceFixture(async (ctx) => {
    const { page, writes } = ctx
    const { open, requests, modules } = await taskFixture(ctx, (route) => route.abort())
    const loaded = page.waitForResponse(
      (reply) =>
        reply.url().includes('/details?') && new URL(reply.url()).searchParams.get('section') === 'children',
    )
    const view = await open('子智能体')
    await loaded
    await view.getByText('子智能体视图加载失败，请刷新页面后重试。').waitFor()
    assert.equal(await view.getByText('隔离观察员').count(), 0)
    assert.equal(await button(view, '刷新').count(), 0)
    await button(view, '关闭子智能体').click()
    await view.waitFor({ state: 'hidden' })
    assert.equal(await page.getByLabel('会话消息输入').inputValue(), '保留草稿')
    assert.deepEqual(modules, ['GET'])
    assert.deepEqual(requests, [['GET', 'children']])
    await page.unroute(bundle)
    await page.reload()
    await ctx.sessionRow('项目 A').locator('.thread-row').click()
    const restored = await open('子智能体')
    await restored.getByText('隔离观察员').waitFor()
    assert.deepEqual(requests, [
      ['GET', 'children'],
      ['GET', 'children'],
    ])
    assert.equal(
      writes.some((path) => /\/(goal|messages|settings)$/.test(path)),
      false,
    )
  }))

test('W19-360/371/431/466/470 opening settings never loads release code for unsupported or inherited values', () =>
  withWorkspaceFixture(async (ctx) => {
    const { page, versions } = ctx
    const assets = []
    const operations = []
    const states = [
      { reason: 'unsupported', writable: false, enabled: null, effective: null, revision: null },
      { reason: null, writable: true, enabled: null, effective: true, revision: 'c'.repeat(64) },
      { reason: null, writable: true, enabled: true, effective: true, revision: 'd'.repeat(64) },
    ]
    page.on('request', (request) => {
      const name = new URL(request.url()).pathname.match(/\/(planControls|PlanRelease)-[^/]+\.js$/)?.[1]
      if (name) assets.push(name)
    })
    await page.route('**/targets/east/plan-tool*', (route) => {
      operations.push(route.request().method())
      return route.fulfill({ json: { targetId: 'east', epoch: versions.east.epoch, ...states.shift() } })
    })
    await page.route('**/targets/east/threads/shared/plan-release*', (route) => {
      operations.push('release')
      return route.fulfill({ status: 503, json: {} })
    })
    const { open, modules } = await taskFixture(ctx, (route) => route.fallback())
    assert.deepEqual(assets, [])
    const plan = await open('工作计划')
    const summary = plan.locator('.plan-tool summary')
    await summary.waitFor()
    assert.deepEqual([assets, operations], [['planControls'], []])
    await summary.click()
    await plan.getByText(/不支持此设置/).waitFor()
    assert.equal(await button(plan, '应用到原会话').count(), 0)
    assert.equal(await button(plan, '开启计划工具').count(), 0)
    await summary.click()
    await summary.click()
    await plan.getByText(/继承）/).waitFor()
    assert.equal(await button(plan, '应用到原会话').count(), 0)
    assert.deepEqual([assets, operations], [['planControls'], ['GET', 'GET']])
    await summary.click()
    await summary.click()
    await button(plan, '应用到原会话').waitFor()
    assert.deepEqual(assets, ['planControls', 'PlanRelease'])
    assert.deepEqual(operations, ['GET', 'GET', 'GET'])
    assert.deepEqual(modules, [])
  }))

for (const [name, asset, section] of [
  ['工作计划', 'planControls', 'plan'],
  ['任务目标', 'TaskGoal', 'goal'],
]) {
  test(
    'W19-043/045/058 only the selected task loads its controls and handles an asset error · ' + section,
    () =>
      withWorkspaceFixture(async (ctx) => {
        const { page, commandWrites } = ctx
        const loads = []
        await page.route(/\/assets\/(TaskGoal|planControls)-[^/]+\.js$/, (route) => {
          loads.push(route.request().url().split('/').at(-1).split('-')[0])
          return route.abort()
        })
        const { open, requests, modules } = await taskFixture(ctx, (route) => route.fallback())
        assert.deepEqual(loads, [])
        const view = await open(name)
        const message = section === 'plan' ? '计划工具设置加载失败' : '任务目标视图加载失败'
        await view.getByRole('alert').filter({ hasText: message }).waitFor()
        assert.deepEqual(loads, [asset])
        assert.deepEqual(requests, [['GET', section]])
        assert.deepEqual(modules, [])
        await button(view, '关闭' + name).click()
        await view.waitFor({ state: 'hidden' })
        assert.equal(await page.getByLabel('会话消息输入').inputValue(), '保留草稿')
        assert.deepEqual(commandWrites, [])
      }),
  )
}
