import assert from 'node:assert/strict'
import test from 'node:test'
import { sendLiveFrame } from '../live-transcript.mjs'
import { withWorkspaceFixture } from '../workspace/fixture.mjs'
import { loginWorkspace } from '../workspace/login.mjs'
import { presentQuestions } from '../workspace/question-cards.mjs'

// Check before Playwright can scroll to make a click pass. Even a partial
// overlap with the approval actions makes the wrong target easy to activate.
async function reachable(page, control) {
  const handle = await control.elementHandle()
  await page.waitForFunction(
    (el) => {
      const box = el.getBoundingClientRect()
      const x = box.x + box.width / 2
      return (
        box.height > 6 &&
        [box.top + 3, box.top + box.height / 2, box.bottom - 3].every((y) =>
          el.contains(document.elementFromPoint(x, y)),
        )
      )
    },
    handle,
    { timeout: 4000 },
  )
}

for (const [width, height, hasTouch] of [
  [761, 840, false],
  [1024, 600, false],
  [1280, 800, false],
  [320, 450, true],
  [390, 844, true],
  [640, 360, true],
  [844, 390, true],
]) {
  test(`W12-147/148 W14-004/008: collapsed approval leaves the last controls reachable at ${width}×${height}`, () =>
    withWorkspaceFixture(
      async (ctx) => {
        const { page } = ctx
        page.setDefaultTimeout(5000)
        const activate = (control) => (hasTouch ? control.tap() : control.click())
        await loginWorkspace(ctx)
        await activate(ctx.sessionRow('项目 A').locator('.thread-row'))
        const chat = page.locator('.chat .transcript')
        await chat.getByText('项目 A 最近消息', { exact: true }).waitFor()
        const banner = page.locator('.interaction-window-stack .interaction-banner')
        await banner.waitFor()
        const execution = chat.getByRole('switch', { name: '实时执行记录', exact: true })
        await reachable(page, execution)
        await chat.dispatchEvent(hasTouch ? 'touchmove' : 'wheel')
        await chat.evaluate((el) => (el.scrollTop -= 300))
        const latest = page.getByRole('button', { name: '跳到最新消息', exact: true })
        await reachable(page, latest)
        await activate(latest)
        await page.locator('.chat .transcript.follow-latest').waitFor()
        for (const state of ['true', 'false']) {
          await reachable(page, execution)
          await activate(execution)
          assert.equal(await execution.getAttribute('aria-checked'), state)
          assert.ok(await banner.isVisible())
        }
        await activate(page.getByRole('button', { name: '关闭待处理交互' }))
        await banner.waitFor({ state: 'detached' })
        await reachable(page, execution)
        assert.deepEqual(
          [ctx.interactionWrites, ctx.windowWrites, ctx.commandWrites, ctx.lifecycleWrites],
          [[], [], [], []],
        )
      },
      { hasTouch, viewport: { width, height } },
    ))
}

test('W12-147: a collapsed prompt does not move the desktop reader away from older messages', () =>
  withWorkspaceFixture(
    async (ctx) => {
      const { page } = ctx
      ctx.updateAttention(false, undefined, false)
      await loginWorkspace(ctx)
      await ctx.sessionRow('项目 A').locator('.thread-row').click()
      const chat = page.locator('.chat .transcript')
      await chat.getByText('项目 A 最近消息', { exact: true }).waitFor()
      await chat.dispatchEvent('wheel')
      await chat.evaluate((el) => (el.scrollTop -= 300))
      await page.locator('.chat .transcript:not(.follow-latest)').waitFor()
      const at = () => chat.evaluate((el) => el.scrollTop)
      const position = await at()
      assert.ok(position > 0)
      presentQuestions(
        ctx,
        [{ id: 'one', header: '问题', question: '确认', isOther: true, options: [{ label: '默认' }] }],
        false,
        true,
      )
      await page.locator('.interaction-window-stack .interaction-banner').waitFor()
      await page.waitForFunction(
        () =>
          parseFloat(getComputedStyle(document.querySelector('.transcript-content'), '::after').height) > 0,
      )
      assert.equal(await at(), position)
      assert.deepEqual([ctx.commandWrites, ctx.windowWrites, ctx.interactionWrites], [[], [], []])
    },
    { viewport: { width: 761, height: 840 } },
  ))

// The thumb label is visible with keyboard focus. A centre click alone misses
// the overlap at the right edge, and locator.click() may move the target first.
async function jumpAtEdge(page, slider, button, hasTouch, nearStart) {
  // After a tap, programmatic focus alone may leave the thumb label hidden.
  await page.getByRole('button', { name: '跳到最新消息' }).focus()
  await page.keyboard.press('Shift+Tab')
  assert.ok(await slider.evaluate((el) => el.matches(':focus-visible')))
  const at = (value) => slider.and(page.locator(`[aria-valuenow="${value}"]`)).waitFor()
  const limit = nearStart ? 0 : 100
  const value = nearStart ? 1 : 99
  const outward = nearStart ? 'ArrowLeft' : 'ArrowRight'
  await slider.press(nearStart ? 'Home' : 'End')
  await at(limit)
  await slider.press(outward)
  await slider.evaluate(() => new Promise(requestAnimationFrame))
  await at(limit)
  await slider.press(nearStart ? 'ArrowRight' : 'ArrowLeft')
  await at(value)
  await slider.press(outward)
  await at(limit)
  await slider.press(nearStart ? 'ArrowDown' : 'ArrowUp')
  await at(value)
  const label = slider.locator('output')
  await label.waitFor()
  assert.equal(await label.innerText(), value + '%')
  assert.equal(await slider.getAttribute('aria-valuetext'), value + '%')
  assert.ok(await slider.evaluate((el) => el.matches(':focus-visible')))
  const edge = await button.evaluate(
    (el, output) => {
      const b = el.getBoundingClientRect()
      const t = output.getBoundingClientRect()
      const x = Math.floor(b.right - 7)
      const y = Math.round(Math.min(b.bottom - 9, Math.max(b.top + 9, t.top + t.height / 2)))
      return {
        x,
        y,
        clear: t.right <= b.left || t.left >= b.right || t.bottom <= b.top || t.top >= b.bottom,
        hit: el.contains(document.elementFromPoint(x, y)),
      }
    },
    await label.elementHandle(),
  )
  assert.ok(edge.clear && edge.hit, JSON.stringify({ value, ...edge }))
  if (hasTouch) await page.touchscreen.tap(edge.x, edge.y)
  else await page.mouse.click(edge.x, edge.y)
  await button.waitFor({ state: 'detached' })
}

async function showUnreadCount(controls, latest) {
  // Stay within the 30-item live frame limit. Each subsequent snapshot
  // overlaps the last one by one message, which must not be counted twice.
  const messages = Array.from({ length: 100 }, (_, index) => ({
    id: 'unread-' + index,
    type: 'userMessage',
    text: '另一端的消息 ' + index,
  }))
  for (const end of [25, 50, 75, 100]) {
    const items = messages.slice(Math.max(0, end - 26), end)
    sendLiveFrame(controls, end > 25, [{ id: 'turn', status: 'inProgress', items }])
    const count = end === 100 ? '99+' : end
    await latest.filter({ hasText: count + ' 条新消息' }).waitFor()
  }
}

for (const [width, height, hasTouch, withUnread = false] of [
  [320, 392, true, true],
  [761, 392, false, true],
  [320, 450, true],
  [640, 360, true],
  [761, 460, false],
  [1024, 480, false],
]) {
  test(`W12-140/143/147/148: long reply scrub and both jumps avoid a collapsed approval at ${width}×${height}`, () =>
    withWorkspaceFixture(
      async (ctx) => {
        const { page, controls } = ctx
        page.setDefaultTimeout(5000)
        const activate = (control) => (hasTouch ? control.tap() : control.click())
        await loginWorkspace(ctx)
        await activate(ctx.sessionRow('项目 A').locator('.thread-row'))
        await controls.waitForLiveSelection('east', 'shared')
        if (withUnread && !hasTouch)
          await page.getByRole('separator', { name: '调整会话列表宽度' }).press('End')
        const chat = page.locator('.chat .transcript')
        const banner = page.locator('.interaction-window-stack .interaction-banner')
        await chat.getByText('项目 A 最近消息', { exact: true }).waitFor()
        await banner.waitFor()
        sendLiveFrame(controls, true, [
          {
            id: 'turn',
            status: 'inProgress',
            items: [
              {
                id: 'long-reply',
                type: 'agentMessage',
                status: 'inProgress',
                text: '长回复首句' + '\n\n继续阅读'.repeat(80),
              },
            ],
          },
        ])
        const reply = chat.locator('.message.agent').filter({ hasText: '长回复首句' })
        await reply.waitFor()
        await page.waitForFunction(() => {
          const pane = document.querySelector('.transcript')
          return pane.scrollHeight - pane.clientHeight - pane.scrollTop <= 1 && pane.scrollTop >= 300
        })
        await chat.dispatchEvent(hasTouch ? 'touchmove' : 'wheel')
        await chat.evaluate((el) => (el.scrollTop -= 300))
        const start = page.getByRole('button', { name: '跳到回复开头' })
        const latest = page.getByRole('button', { name: '跳到最新消息' })
        const slider = page.getByRole('slider', { name: '当前回复阅读进度' })
        await latest.waitFor()
        await slider.waitFor({ state: 'attached' })
        const box = await slider.boundingBox()
        // The thumb has a 7px inset at each end. Both endpoints must be distinct.
        assert.ok(box && box.height >= 40, 'The reader must leave usable travel for the progress slider')
        await reachable(page, slider)
        const x = box.x + box.width / 2
        const y = box.y + box.height / 2
        const from = box.y + box.height - 8
        const touch =
          hasTouch && page.context().browser().browserType().name() === 'chromium'
            ? await page.context().newCDPSession(page)
            : null
        if (touch) {
          await touch.send('Input.dispatchTouchEvent', { type: 'touchStart', touchPoints: [{ x, y: from }] })
          await touch.send('Input.dispatchTouchEvent', { type: 'touchMove', touchPoints: [{ x, y }] })
        } else {
          await page.mouse.move(x, from)
          await page.mouse.down()
          await page.mouse.move(x, y, { steps: 8 })
        }
        try {
          await slider.locator('output').waitFor()
          await slider.evaluate(() => new Promise(requestAnimationFrame))
          assert.ok(Math.abs(Number(await slider.getAttribute('aria-valuenow')) - 50) < 2)
          const pane = await chat.boundingBox()
          const body = await reply.boundingBox()
          assert.ok(Math.abs(body.y + body.height / 2 - pane.y - pane.height / 2) < body.height * 0.02)
        } finally {
          if (touch) {
            await touch.send('Input.dispatchTouchEvent', { type: 'touchEnd', touchPoints: [] })
            await touch.detach()
          } else await page.mouse.up()
        }
        const halfway = await chat.evaluate((el) => el.scrollTop)
        await slider.press('ArrowUp')
        assert.ok((await chat.evaluate((el) => el.scrollTop)) < halfway)
        await reachable(page, start)
        await activate(start)
        await start.waitFor({ state: 'detached' })
        await reachable(page, latest)
        await activate(latest)
        await page.locator('.chat .transcript.follow-latest').waitFor()
        await latest.waitFor({ state: 'detached' })
        await chat.dispatchEvent(hasTouch ? 'touchmove' : 'wheel')
        await chat.evaluate((el) => (el.scrollTop -= 300))
        await latest.waitFor()
        if (withUnread) {
          await showUnreadCount(controls, latest)
          const area = await chat.boundingBox()
          const first = await start.boundingBox()
          const last = await latest.boundingBox()
          if (!hasTouch) assert.ok(area.width <= 310)
          assert.ok(last.x + last.width <= first.x, 'The two buttons must fit side by side')
          for (const b of [first, last]) {
            assert.ok(b.x >= area.x && b.x + b.width <= area.x + area.width, JSON.stringify({ area, b }))
            assert.ok(b.y >= area.y && b.y + b.height <= area.y + area.height)
          }
          await reachable(page, start)
          await reachable(page, latest)
        }
        await jumpAtEdge(page, slider, start, hasTouch, true)
        const offset = await reply.evaluate(
          (el) => el.getBoundingClientRect().top - el.closest('.transcript').getBoundingClientRect().top,
        )
        assert.ok(Math.abs(offset - 8) < 2)
        await jumpAtEdge(page, slider, latest, hasTouch, false)
        await page.locator('.chat .transcript.follow-latest').waitFor()
        await page.waitForFunction(() => {
          const pane = document.querySelector('.transcript')
          return Math.abs(pane.scrollHeight - pane.clientHeight - pane.scrollTop) <= 1
        })
        assert.ok(await banner.isVisible())
        assert.deepEqual(
          [ctx.interactionWrites, ctx.windowWrites, ctx.commandWrites, ctx.lifecycleWrites],
          [[], [], [], []],
        )
      },
      { hasTouch, viewport: { width, height } },
    ))
}
