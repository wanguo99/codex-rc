import assert from 'node:assert/strict'
import test from 'node:test'
import { openSessionActions } from '../session-inspection.mjs'
import { sendLiveFrame } from '../live-transcript.mjs'
import { withWorkspaceFixture } from '../workspace/fixture.mjs'
import { loginWorkspace } from '../workspace/login.mjs'

const scope = { targetId: 'east', epoch: 'east-epoch', threadId: 'shared' }
const button = (root, name) => root.getByRole('button', { name, exact: true })
const select = async (ctx) => {
  ctx.page.setDefaultTimeout(8000)
  ctx.updateAttention(false, undefined, false)
  await loginWorkspace(ctx)
  await ctx.sessionRow('项目 A').click()
  await ctx.page.getByLabel('会话消息输入').waitFor()
}
async function openDetails(page) {
  await button(await openSessionActions(page), '会话详情').click()
  const details = page.getByRole('dialog', { name: '会话详情' }).locator('.thread-extra')
  await details.waitFor()
  return details
}

test('W12-051 overview uses the scoped control summary, aborts on leaving and cannot leak a late response', () =>
  withWorkspaceFixture(async (ctx) => {
    const { page, sessionRow } = ctx
    const updatedAt = 1735691123
    Object.assign(ctx.a, { updatedAt, source: 'cli' })
    await page.addInitScript(() => {
      const send = window.fetch
      window.pendingDetails = []
      window.fetch = function (input, init) {
        const path = new URL(input.url || input, location.origin).pathname
        if (!path.endsWith('/details')) return send.call(this, input, init)
        const target = path.split('/')[4]
        return new Promise((resolve) => {
          pendingDetails.push({
            target,
            signal: init?.signal ?? input.signal,
            finish: () =>
              resolve(
                Response.json({
                  targetId: target,
                  epoch: target + '-epoch',
                  threadId: 'shared',
                  thread: { id: 'shared' },
                  children: { items: [] },
                  goal: { goal: { objective: '目标 ' + target, status: 'active' } },
                }),
              ),
          })
        })
      }
    })
    await select(ctx)
    const first = await openDetails(page)
    await button(first, '概览').click()
    const localTime = await page.evaluate((value) => new Date(value * 1000).toLocaleString(), updatedAt)
    assert.deepEqual(await first.locator('p').allTextContents(), [
      '会话：shared',
      '来源：cli · idle',
      '最后活动：' + localTime,
      '分叉功能：等待官方真实隔离验收，当前不可用。',
    ])
    assert.equal(await first.locator('button:not(nav button), a').count(), 0)
    await button(page, '关闭会话详情').click()
    await sessionRow('项目 B').click()
    const second = await openDetails(page)
    await page.waitForFunction(() => pendingDetails.length === 2)
    await page.evaluate(() => pendingDetails[1].finish())
    await second.getByText('目标 west', { exact: true }).waitFor()
    await page.evaluate(async () => {
      pendingDetails[0].finish()
      await new Promise((resolve) => requestAnimationFrame(resolve))
    })
    assert.deepEqual(await page.evaluate(() => pendingDetails.map((r) => [r.target, r.signal.aborted])), [
      ['east', true],
      ['west', false],
    ])
    assert.equal(await second.locator('.goal-card p').innerText(), '目标 west')
    assert.equal(await page.getByText('目标 east').count(), 0)
    assert.deepEqual([ctx.commandWrites, ctx.lifecycleWrites], [[], []])
  }))

test('W12-052 model and usage keep zero percent, distinguish missing values and switch tabs without reads', () =>
  withWorkspaceFixture(async (ctx) => {
    const { page, sessionRow } = ctx
    Object.assign(ctx.a, { actualModel: 'fixture-reroute', contextRemainingPercent: 0 })
    const reads = []
    await page.route('**/threads/*/details*', (route) => {
      const target = new URL(route.request().url()).pathname.split('/')[4]
      reads.push(target)
      return route.fulfill({
        json: {
          ...scope,
          targetId: target,
          epoch: target + '-epoch',
          thread: { id: 'shared' },
          children: { items: [] },
          goal: { goal: null },
        },
      })
    })
    await select(ctx)
    const first = await openDetails(page)
    const entry = button(first, '模型/使用量')
    await entry.click()
    const unavailable = '手动上下文压缩：等待官方真实隔离验收，当前不可用。'
    assert.deepEqual(await first.locator('p').allTextContents(), [
      '后续模型：fixture-model',
      '当前轮次重路由：fixture-reroute',
      '上下文估计剩余：0%',
      unavailable,
    ])
    await button(first, '概览').click()
    await entry.press('Enter')
    assert.equal(await entry.getAttribute('aria-pressed'), 'true')
    assert.equal(await first.locator('button:not(nav button), a').count(), 0)
    assert.deepEqual(reads, ['east'])
    await button(page, '关闭会话详情').click()
    await sessionRow('项目 B').click()
    const second = await openDetails(page)
    await button(second, '模型/使用量').click()
    assert.deepEqual(await second.locator('p').allTextContents(), [
      '后续模型：未知',
      '当前轮次重路由：未知',
      '上下文估计剩余：未知%',
      unavailable,
    ])
    assert.deepEqual(reads, ['east', 'west'])
    assert.deepEqual([ctx.commandWrites, ctx.settingsWrites, ctx.lifecycleWrites], [[], [], []])
  }))

// test_plan_proposals.py verifies native plan → agentMessage for history and WSS.
// Exercise the corresponding wire representation through the real workspace.
test('W13-043 history and live plan projections keep one formatted reply with the current copy action', () =>
  withWorkspaceFixture(async (ctx) => {
    const { page, controls } = ctx
    await page.addInitScript(() => {
      window.copies = []
      Object.defineProperty(navigator, 'clipboard', {
        value: { writeText: async (value) => copies.push(value) },
      })
    })
    const reads = []
    const text = '## Proposal'
    const item = { id: 'proposal', type: 'agentMessage', text, status: 'completed' }
    const turn = { id: 'a', items: [item], status: 'completed', hasActivity: false }
    await page.route('**/targets/east/threads/shared/transcript*', (route) => {
      reads.push('history')
      return route.fulfill({ json: { ...scope, turns: [turn], nextCursor: null } })
    })
    await select(ctx)
    await controls.waitForLiveSelection('east', 'shared')
    const chat = page.locator('.transcript')
    const reply = chat.locator('.message.agent')
    const copy = reply.getByTitle('复制消息')
    await reply.getByRole('heading', { name: 'Proposal' }).waitFor()
    assert.equal(await reply.count(), 1)
    assert.equal(await reply.locator('h2').innerText(), 'Proposal')
    assert.equal(await chat.locator('.tool-item').count(), 0)
    assert.equal(await copy.count(), 1)
    await copy.click()
    const live = { id: 'b', status: 'inProgress', hasActivity: false }
    const partial = { id: 'draft', type: 'agentMessage', status: 'inProgress' }
    sendLiveFrame(controls, true, [{ ...live, items: [{ ...partial, text: '# Draft' }] }])
    await reply.getByText('Draft', { exact: true }).waitFor()
    sendLiveFrame(controls, false, [{ ...live, items: [{ ...partial, delta: ' body' }] }])
    await reply.getByText('Draft body', { exact: true }).waitFor()
    const end = {
      ...live,
      status: 'completed',
      items: [{ ...partial, status: 'completed', text: '# Final\n\n**ready**' }],
    }
    sendLiveFrame(controls, false, [end])
    await reply.getByText('ready', { exact: true }).waitFor()
    assert.deepEqual(await reply.locator('h1,h2,strong').allTextContents(), ['Proposal', 'Final', 'ready'])
    assert.equal(await reply.count(), 2)
    assert.equal(await chat.getByText(/Draft/).count(), 0)
    assert.equal(await chat.locator('.tool-item').count(), 0)
    assert.equal(await copy.count(), 2)
    await copy.last().click()
    assert.deepEqual(await page.evaluate(() => copies), [text, end.items[0].text])
    assert.deepEqual([reads, ctx.commandWrites, ctx.lifecycleWrites], [['history'], [], []])
  }))

test('W14-170 a historical command exits phone reading, interactive descendants preserve the draft and mode', () =>
  withWorkspaceFixture(
    async (ctx) => {
      const { page } = ctx
      const reads = []
      await page.route('**/targets/east/threads/shared/transcript*', (route) =>
        route.fulfill({
          json: {
            ...scope,
            nextCursor: null,
            turns: ['past', 'latest'].map((id) => ({
              id,
              status: 'completed',
              hasActivity: true,
              items: [{ id, type: 'agentMessage', text: id }],
            })),
          },
        }),
      )
      await page.route('**/turns/*/activity*', (route) => {
        reads.push(new URL(route.request().url()).pathname.split('/').at(-2))
        return route.fulfill({
          json: {
            items: [
              {
                id: 'event',
                type: 'commandExecution',
                status: 'completed',
                text: '历史命令正文',
                output: '合成输出',
              },
            ],
            nextCursor: null,
          },
        })
      })
      await select(ctx)
      const input = page.getByLabel('会话消息输入')
      const draft = '尚未发送的阅读草稿'
      await input.fill(draft)
      await input.blur()
      const chat = page.locator('.chat')
      await button(chat, '执行记录').tap()
      const command = chat.getByText('历史命令正文', { exact: true })
      const reading = page.locator('.workspace.chat-reading')
      await command.tap()
      await reading.waitFor()
      assert.ok(await input.isHidden())
      const view = button(chat, '查看输出详情')
      await view.tap()
      const dialog = page.getByRole('dialog', { name: '输出详情' })
      const output = dialog.getByText('合成输出', { exact: true })
      await output.waitFor()
      assert.equal(await reading.count(), 1)
      // W14-172 keeps ordinary detail text inside the reading area.
      await output.tap()
      assert.equal(await reading.count(), 0)
      assert.ok(await dialog.isVisible())
      await output.tap()
      assert.equal(await reading.count(), 1)
      await button(dialog, '关闭详情').tap()
      await dialog.waitFor({ state: 'detached' })
      assert.ok(await input.isHidden())
      const retained = await command.evaluate(async (el) => {
        const flags = []
        for (const tag of ['a', 'button', 'span']) {
          const control = document.createElement(tag)
          if (tag === 'a') control.href = '#'
          if (tag === 'span') control.tabIndex = 0
          el.append(control)
          control.dispatchEvent(new MouseEvent('click', { bubbles: true, cancelable: true }))
          await new Promise((resolve) => requestAnimationFrame(resolve))
          flags.push(!!document.querySelector('.workspace.chat-reading'))
          control.remove()
        }
        return flags
      })
      assert.deepEqual(retained, [true, true, true])
      await command.tap()
      await input.waitFor()
      assert.equal(await reading.count(), 0)
      assert.equal(await input.inputValue(), draft)
      assert.equal(await command.count(), 1)
      assert.deepEqual([reads, ctx.commandWrites, ctx.lifecycleWrites], [['past'], [], []])
    },
    { viewport: { width: 375, height: 720 }, hasTouch: true },
  ))
