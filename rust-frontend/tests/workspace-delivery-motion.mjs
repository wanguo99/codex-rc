import assert from 'node:assert/strict'
import { engine } from './fixture-browser.mjs'
import { withWorkspaceFixture } from './workspace/fixture.mjs'
import { loginWorkspace } from './workspace/login.mjs'

async function preference(page, reduce) {
  await page.emulateMedia({ reducedMotion: reduce ? 'reduce' : 'no-preference' })
  await page.waitForFunction(
    (expected) => matchMedia('(prefers-reduced-motion: reduce)').matches === expected,
    reduce,
  )
}
async function motion(node) {
  return node.evaluate((e) => {
    const s = getComputedStyle(e)
    const seconds = (value) => parseFloat(value) / (value.endsWith('ms') ? 1000 : 1)
    return {
      animation: s.animationName,
      duration: seconds(s.animationDuration),
      transition: seconds(s.transitionDuration),
      scroll: s.scrollBehavior,
      border: s.borderTopStyle,
      repeat: s.animationIterationCount,
      state: e.getAttribute('data-state'),
    }
  })
}
function reduced(state) {
  assert.equal(state.animation, 'none')
  assert.ok(state.duration <= 0.00001)
  assert.equal(state.transition, 0)
  assert.equal(state.scroll, 'auto')
}

await withWorkspaceFixture(
  async (ctx) => {
    const { page, api, commandRecords } = ctx
    const errors = []
    page.on('pageerror', (e) => errors.push(e.name))
    ctx.updateAttention(false, undefined, false)
    await loginWorkspace(ctx)
    await page.setViewportSize({ width: 375, height: 720 })
    const drawer = page.getByRole('dialog', { name: '导航侧栏' })
    await preference(page, false)
    await page.getByRole('button', { name: '展开导航侧栏' }).press('Enter')
    const sliding = await motion(drawer)
    assert.equal(sliding.animation, 'rail-enter')
    assert.equal(sliding.duration, 0.19)
    await preference(page, true)
    reduced(await motion(drawer))
    const body = await motion(page.locator('body'))
    assert.ok(body.duration <= 0.00001 && body.transition <= 0.00001)
    assert.equal(body.scroll, 'auto')
    console.log(JSON.stringify({ engine, ok: 'W24-201' }))
    await preference(page, false)
    assert.deepEqual(await motion(drawer), sliding)
    await preference(page, true)
    await page.keyboard.press('Escape')
    await drawer.waitFor({ state: 'detached' })
    await ctx.sessionRow('项目 A').locator('.thread-row').click()
    await page.getByText('项目 A 最近消息', { exact: true }).waitFor()
    await page.locator('.attach-button:enabled').waitFor()
    const input = page.getByLabel('会话消息输入')
    const path = api + '/targets/east/threads/shared/messages'
    const gate = Promise.withResolvers()
    const requests = []
    // Hold a single synthetic, in-page API route until the real composer renders
    // its submitting state. The fixture serves the same receipt on later reads.
    await page.route('**' + path, async (route) => {
      const request = route.request()
      const { operationId } = request.postDataJSON()
      requests.push(operationId)
      await gate.promise
      const receipt = {
        targetId: 'east',
        threadId: 'shared',
        operationId,
        action: 'message',
        state: 'awaiting_confirmation',
        reviewed: false,
        updatedAt: 1,
        accepted: true,
      }
      commandRecords.push(receipt)
      await route.fulfill({ json: receipt })
    })
    const text = '合成动效验收'
    const bubble = page.locator('.message.user').filter({ hasText: text })
    const marker = (label) => bubble.getByRole('status', { name: label, exact: true })
    async function delivery(label, state, reduce) {
      await preference(page, reduce)
      const actual = await motion(marker(label))
      assert.equal(actual.state, state)
      if (reduce) {
        reduced(actual)
        assert.equal(actual.border, 'dotted')
      } else {
        assert.equal(actual.animation, 'scan-spin')
        assert.equal(actual.duration, 0.85)
        assert.equal(actual.repeat, 'infinite')
        assert.equal(actual.border, 'solid')
      }
      assert.equal(await bubble.count(), 1)
    }
    try {
      await input.fill(text)
      const [message] = await Promise.all([
        page.waitForRequest('**' + path),
        page.locator('button.send').click(),
      ])
      assert.equal(message.method(), 'POST')
      assert.ok(message.postDataJSON().operationId)
      await delivery('发送中', 'submitting', true)
      console.log(JSON.stringify({ engine, ok: 'W24-202' }))
      await delivery('发送中', 'submitting', false)
      console.log(JSON.stringify({ engine, ok: 'W24-204' }))
      await delivery('发送中', 'submitting', true)
    } finally {
      gate.resolve()
    }
    await delivery('已提交，等待确认', 'awaiting_confirmation', true)
    await delivery('已提交，等待确认', 'awaiting_confirmation', false)
    await delivery('已提交，等待确认', 'awaiting_confirmation', true)
    assert.equal(requests.length, 1)
    assert.equal(commandRecords.filter((record) => record.operationId === requests[0]).length, 1)
    assert.equal(await input.inputValue(), '')
    assert.deepEqual(errors, [])
    console.log(JSON.stringify({ engine, ok: 'W24-203' }))
  },
  { hasTouch: true },
)
