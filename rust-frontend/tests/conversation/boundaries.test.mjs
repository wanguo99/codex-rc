import assert from 'node:assert/strict'
import test from 'node:test'
import { withWorkspaceFixture } from '../workspace/fixture.mjs'
import { loginWorkspace } from '../workspace/login.mjs'
import { sendLiveFrame } from '../live-transcript.mjs'

const turn = (id, key, text) => ({
  id,
  status: 'completed',
  items: [{ id: key, type: 'agentMessage', text }],
})

async function open(ctx, first, active = false) {
  const { page, sessionRow, a } = ctx
  page.setDefaultTimeout(6000)
  ctx.updateAttention(false, undefined, false)
  if (active) Object.assign(a, { status: 'active', activeTurnId: 'sample' })
  await page.route('**/targets/east/threads/shared/transcript*', (r) =>
    r.fulfill({
      json: {
        targetId: 'east',
        threadId: 'shared',
        epoch: ctx.versions.east.epoch,
        turns: [first],
        nextCursor: null,
      },
    }),
  )
  await loginWorkspace(ctx)
  await sessionRow('项目 A').locator('.thread-row').click()
  const pane = page.locator('.transcript')
  await pane.locator('.message.agent .bubble').first().waitFor()
  return pane
}

for (const sameTurn of [false, true]) {
  test('W12-088 · a discontinuous live page gets a gap immediately before the new slice · ' + sameTurn, () =>
    withWorkspaceFixture(async (ctx) => {
      const pane = await open(ctx, turn('prior', 'left', '缺口之前'))
      await ctx.controls.waitForLiveSelection('east', 'shared')
      sendLiveFrame(ctx.controls, true, [turn(sameTurn ? 'prior' : 'new', 'right', '缺口之后')])
      await pane.getByText('缺口之后', { exact: true }).waitFor()
      const gap = pane.getByRole('button', { name: '部分消息尚未同步 · 继续加载中间记录' })
      await gap.waitFor()
      assert.equal(await gap.count(), 1)
      assert.deepEqual(
        await pane
          .locator('.message.agent .bubble, button.outline')
          .evaluateAll((nodes) =>
            nodes
              .map((node) => node.innerText.trim())
              .filter((s) => s.includes('缺口') || s.includes('尚未同步')),
          ),
        ['缺口之前', '部分消息尚未同步 · 继续加载中间记录', '缺口之后'],
      )
      assert.equal(ctx.commandWrites.length, 0)
    }),
  )
}

test('W12-127 · sending from an earlier reading position follows the tail before the receipt', () =>
  withWorkspaceFixture(async (ctx) => {
    const { page } = ctx
    const text = Array.from({ length: 100 }, (_, i) => '历史段落 ' + i).join('\n\n')
    const pane = await open(ctx, turn('past', 'paragraphs', text))
    await page.waitForFunction(() => document.querySelector('.transcript')?.scrollTop > 1000)
    await page.evaluate(() => document.fonts.ready)
    await pane.evaluate((el) => {
      el.dispatchEvent(new WheelEvent('wheel', { deltaY: -900 }))
      el.scrollTop = 360
      el.dispatchEvent(new Event('scroll'))
    })
    await page.getByRole('button', { name: '跳到最新消息' }).waitFor()
    const path = '**/targets/east/threads/shared/messages'
    const gate = Promise.withResolvers()
    let pending = 0
    await page.route(path, async (route) => {
      pending++
      await gate.promise
      await route.fallback()
    })
    try {
      await page.getByLabel('会话消息输入').fill('新一条消息')
      const sent = page.waitForRequest(path)
      await page.locator('button.send:enabled').click()
      await sent
      await page.locator('.transcript.follow-latest').waitFor()
      assert.equal(pending, 1)
      assert.equal(ctx.commandWrites.length, 0)
      assert.ok(await pane.evaluate((el) => Math.abs(el.scrollHeight - el.clientHeight - el.scrollTop) < 2))
      assert.equal(await page.getByRole('button', { name: '跳到最新消息' }).count(), 0)
      const receipt = page.waitForResponse(path)
      gate.resolve()
      assert.ok((await receipt).ok())
      assert.equal(ctx.commandWrites.length, 1)
    } finally {
      gate.resolve()
    }
  }))

test('W13-197/198 · Enter and Space keep the table reader open while expanding and folding the status', () =>
  withWorkspaceFixture(async (ctx) => {
    const { page } = ctx
    await page.setViewportSize({ width: 880, height: 860 })
    const row = (s) => '|' + Array(32).fill(s).join('|') + '|'
    const pane = await open(ctx, turn('example', 'table', ['列名', '---', '示例'].map(row).join('\n')), true)
    const fold = page.locator('.session-status-bar .status-fold')
    await fold.waitFor()
    await pane.getByRole('button', { name: '阅读表格' }).press('Enter')
    const viewer = page.locator('.table-reader')
    await viewer.getByRole('button', { name: '关闭表格阅读' }).waitFor()
    await page.keyboard.press('Shift+Tab')
    const focused = () => fold.evaluate((node) => node === document.activeElement)
    assert.ok(await focused())
    await page.keyboard.press('Enter')
    assert.equal(await fold.getAttribute('aria-expanded'), 'true')
    assert.ok(await viewer.isVisible())
    assert.ok(await focused())
    await page.keyboard.press('Space')
    assert.equal(await fold.getAttribute('aria-expanded'), 'false')
    assert.ok(await viewer.isVisible())
    assert.ok(await focused())
    assert.equal(ctx.commandWrites.length, 0)
  }))
