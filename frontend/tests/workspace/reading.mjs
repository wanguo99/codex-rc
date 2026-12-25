import assert from 'node:assert/strict'
import test from 'node:test'
import { withWorkspaceFixture } from './fixture.mjs'
import { loginWorkspace } from './login.mjs'
import { openSessionMenu } from '../session-inspection.mjs'
import { sendLiveFrame } from '../live-transcript.mjs'

test('chat: fullscreen centers desktop replies at the saved content width', async () => {
  await withWorkspaceFixture(async (ctx) => {
    const { page, sessionRow } = ctx
    ctx.updateAttention(false, undefined, false)
    await page.setViewportSize({ width: 1600, height: 900 })
    await loginWorkspace(ctx)
    await sessionRow('项目 A').click()
    const reply = page.locator('.transcript .message.agent .bubble').first()
    await reply.waitFor()
    for (const percent of [60, 80, 100]) {
      await page.getByRole('button', { name: '系统设置', exact: true }).click()
      const dialog = page.getByRole('dialog', { name: '系统设置' })
      await dialog.getByRole('slider', { name: '桌面正文宽度' }).fill(String(percent))
      await dialog.getByRole('button', { name: '保存设置' }).click()
      await dialog.getByRole('status').filter({ hasText: '已保存' }).waitFor()
      await dialog.getByRole('button', { name: '关闭设置', exact: true }).click()
      await dialog.waitFor({ state: 'hidden' })
      await page.getByRole('button', { name: '窗口内全屏' }).click()
      await page.locator('.workspace.chat-fullscreen').waitFor()
      const box = await reply.boundingBox()
      const available = await page.locator('.chat .transcript').evaluate((el) => el.clientWidth)
      assert.ok(Math.abs(box.width - (available * percent) / 100) < 2, JSON.stringify(box))
      assert.ok(Math.abs(box.x + box.width / 2 - 800) < 1, JSON.stringify(box))
      await page.getByRole('button', { name: '退出全屏' }).click()
    }
  })
})

test('chat: fullscreen preserves drafts and shows the complete working directory on narrow screens', async () => {
  await withWorkspaceFixture(async (ctx) => {
    const { page, sessionRow, a } = ctx
    page.setDefaultTimeout(6000)
    ctx.updateAttention(false, undefined, false)
    a.cwd = '/fixture/workspace/' + 'deep-directory-'.repeat(6) + 'project'
    await loginWorkspace(ctx)
    await sessionRow('项目 A').click()
    const input = page.getByLabel('会话消息输入')
    await input.fill('未发送的阅读草稿')
    assert.equal(await page.locator('.chat-device').textContent(), 'east')
    assert.equal((await page.locator('.chat-header').textContent()).includes(a.cwd), false)
    assert.equal(await page.getByRole('button', { name: 'SSH 终端' }).count(), 0)
    assert.deepEqual(
      await page
        .locator('.chat-header .header-more')
        .evaluateAll((items) => items.map((el) => el.getAttribute('aria-label'))),
      ['窗口内全屏', '当前会话更多操作'],
    )
    const enter = page.getByRole('button', { name: '窗口内全屏' })
    const exit = page.getByRole('button', { name: '退出全屏' })
    const list = page.locator('aside.sessions')
    const chat = page.locator('main.chat')
    await page.setViewportSize({ width: 860, height: 890 })
    await page.evaluate(() => {
      window.fullscreenCalls = 0
      Object.defineProperty(document, 'fullscreenEnabled', { value: true, configurable: true })
      document.documentElement.requestFullscreen = async () => {
        window.fullscreenCalls++
      }
    })
    const width = (await chat.boundingBox()).width
    await enter.click()
    await page.locator('.workspace.chat-fullscreen').waitFor()
    await list.waitFor({ state: 'hidden' })
    assert.equal(await page.locator('.rail').isVisible(), false)
    assert.ok((await chat.boundingBox()).width > width)
    assert.deepEqual(await chat.boundingBox(), { x: 0, y: 0, width: 860, height: 890 })
    assert.equal(await page.evaluate(() => window.fullscreenCalls), 0)
    await input.waitFor()
    assert.equal(await input.inputValue(), '未发送的阅读草稿')
    await page.getByRole('button', { name: '收起输入区' }).click()
    await input.waitFor({ state: 'hidden' })
    await page.getByRole('button', { name: '展开输入区' }).click()
    assert.equal(await input.inputValue(), '未发送的阅读草稿')
    await exit.click()
    await list.waitFor()
    assert.equal((await chat.boundingBox()).width, width)
    assert.equal(await input.inputValue(), '未发送的阅读草稿')
    await page.evaluate(() =>
      Object.defineProperty(document, 'fullscreenEnabled', { value: false, configurable: true }),
    )
    await enter.click()
    await page.keyboard.press('Escape')
    await list.waitFor()
    assert.equal(await page.getByRole('dialog').count(), 0)
    await page.setViewportSize({ width: 320, height: 568 })
    await enter.waitFor({ state: 'detached' })
    const blank = page.getByRole('region', { name: '会话消息', exact: true })
    const tapBlank = () => blank.click({ position: { x: 2, y: 30 } })
    await tapBlank()
    await input.waitFor({ state: 'hidden' })
    assert.equal(await page.getByRole('button', { name: '展开输入区' }).count(), 0)
    assert.equal(await page.locator('.session-status-bar').isVisible(), false)
    await tapBlank()
    await input.waitFor()
    assert.equal(await input.inputValue(), '未发送的阅读草稿')
    const menu = await openSessionMenu(page)
    const path = menu.locator('.menu-session-directory')
    assert.equal(await path.textContent(), a.cwd)
    assert.ok(
      await path.evaluate(
        (el) =>
          el.scrollWidth <= el.clientWidth &&
          el.getBoundingClientRect().top >= el.previousElementSibling.getBoundingClientRect().bottom,
      ),
    )
    await page.keyboard.press('Escape')
    await menu.waitFor({ state: 'hidden' })
    assert.equal(await page.locator('.chat-header').isVisible(), true)
    await page.getByRole('button', { name: '返回会话列表' }).click()
    await list.waitFor()
    await sessionRow('项目 A').click()
    await page.locator('.workspace:not(.chat-fullscreen)').waitFor()
    assert.equal(await input.inputValue(), '未发送的阅读草稿')
    assert.equal(ctx.commandWrites.length, 0)
  })
})

test('chat: jump to a long reply, hold the reading position, and restore tail following', async () => {
  await withWorkspaceFixture(async (ctx) => {
    const { page, sessionRow, controls, updateAttention } = ctx
    updateAttention(false, undefined, false)
    await loginWorkspace(ctx)
    await sessionRow('项目 A').click()
    await page.getByText('项目 A 最近消息', { exact: true }).waitFor()
    const start = page.getByRole('button', { name: '跳到回复开头' })
    const latest = page.getByRole('button', { name: '跳到最新消息' })
    const pane = page.locator('.transcript')
    async function scrollUp() {
      // Font loading and live layout can still resize the pane after the
      // reply becomes visible. Verify that a real upward scroll is possible.
      await pane.evaluate(async (el) => {
        await document.fonts.ready
        let last = ''
        for (let frame = 0; frame < 60; frame++) {
          await new Promise((resolve) => requestAnimationFrame(resolve))
          const geometry = [el.scrollTop, el.scrollHeight, el.clientHeight].join('/')
          if (el.scrollTop >= 160 && geometry === last) return
          last = geometry
        }
        throw new Error('Transcript not ready to scroll (top/height/viewport): ' + last)
      })
      await pane.hover()
      await page.mouse.wheel(0, -160)
      await page.waitForFunction(() => {
        const el = document.querySelector('.transcript')
        return el.scrollHeight - el.clientHeight - el.scrollTop >= 100
      })
    }
    async function checkJumpPositions() {
      await scrollUp()
      await latest.waitFor()
      const [area, up, down] = await Promise.all([
        pane.boundingBox(),
        start.boundingBox(),
        latest.boundingBox(),
      ])
      assert.ok(up.y > area.y && up.y - area.y <= 50)
      assert.ok(up.y + up.height < down.y)
      assert.ok(Math.abs(up.x + up.width - down.x - down.width) < 1)
      assert.ok(Math.abs(area.x + area.width - up.x - up.width - 14) < 1)
      assert.ok(Math.abs(area.y + area.height - down.y - down.height - 10) < 1)
      await page.mouse.move(0, 0)
      for (const button of [start, latest]) {
        assert.ok(await button.evaluate((el) => Number(getComputedStyle(el).opacity) < 1))
      }
    }
    const reply = pane.locator('.message.agent').filter({ hasText: '长回复首句' })
    const stream = (patch, reset = false) =>
      sendLiveFrame(controls, reset, [
        {
          id: 'turn',
          status: 'inProgress',
          items: [{ id: 'long-reply', type: 'agentMessage', status: 'inProgress', ...patch }],
        },
      ])
    const slider = page.getByRole('slider', { name: '当前回复阅读进度' })
    async function scrub() {
      await scrollUp()
      await slider.waitFor({ timeout: 3000 })
      const box = await slider.boundingBox()
      const x = box.x + box.width / 2
      const touch =
        page.viewportSize().width < 500 && page.context().browser().browserType().name() === 'chromium'
          ? await page.context().newCDPSession(page)
          : null
      if (touch) {
        await touch.send('Input.dispatchTouchEvent', {
          type: 'touchStart',
          touchPoints: [{ x, y: box.y + box.height - 8 }],
        })
        await touch.send('Input.dispatchTouchEvent', {
          type: 'touchMove',
          touchPoints: [{ x, y: box.y + box.height / 2 }],
        })
      } else {
        await page.mouse.move(x, box.y + box.height - 8)
        await page.mouse.down()
        await page.mouse.move(x, box.y + box.height / 2, { steps: 8 })
      }
      await page.locator('.reply-track output').waitFor({ timeout: 2000 })
      // seek() moves the pane immediately, then publishes progress on the next frame.
      await slider.evaluate(() => new Promise(requestAnimationFrame))
      assert.ok(Math.abs(Number(await slider.getAttribute('aria-valuenow')) - 50) < 2)
      const area = await pane.boundingBox()
      const body = await reply.boundingBox()
      assert.ok(Math.abs(body.y + body.height / 2 - area.y - area.height / 2) < body.height * 0.02)
      if (touch) {
        await touch.send('Input.dispatchTouchEvent', { type: 'touchEnd', touchPoints: [] })
        await touch.detach()
      } else await page.mouse.up()
      await slider.press('Home')
      await start.waitFor({ state: 'detached', timeout: 2000 })
      await slider.press('End')
      await start.waitFor({ timeout: 2000 })
      await slider.press('ArrowUp')
      await slider.blur()
      await latest.click({ timeout: 2000 })
      await latest.waitFor({ state: 'detached' })
    }
    stream({ text: '长回复首句' }, true)
    await reply.waitFor()
    assert.equal(await slider.count(), 0)
    assert.equal(await start.count(), 0)
    await scrollUp()
    await latest.waitFor()
    await latest.click()
    await latest.waitFor({ state: 'detached' })
    stream({ delta: '\n\n继续阅读'.repeat(65) })
    await start.waitFor()
    await scrub()
    await checkJumpPositions()
    // A second scroll renews the delay, even when both actions remain available.
    await page.waitForTimeout(1800)
    await scrollUp()
    await page.waitForTimeout(1500)
    assert.ok(await start.isVisible())
    assert.ok(await latest.isVisible())
    await start.waitFor({ state: 'hidden', timeout: 3000 })
    await latest.waitFor({ state: 'hidden', timeout: 1000 })
    assert.ok(await slider.isHidden())
    await scrollUp()
    await start.waitFor({ timeout: 2000 })
    await latest.waitFor({ timeout: 2000 })
    await start.click()
    await start.waitFor({ state: 'detached' })
    await latest.waitFor()
    const top = async () => (await reply.boundingBox()).y - (await pane.boundingBox()).y
    assert.ok(Math.abs((await top()) - 8) < 2)
    stream({ delta: '\n\n末尾新增' })
    await reply.getByText('末尾新增', { exact: true }).waitFor()
    assert.ok(Math.abs((await top()) - 8) < 2)
    await page.setViewportSize({ width: 375, height: 750 })
    await page.locator('.workspace.mobile-layout .transcript').waitFor()
    // The desktop list may briefly squeeze the reply before the mobile layout takes over.
    await latest.click({ trial: true })
    assert.ok(Math.abs((await top()) - 8) < 2)
    await latest.click()
    await latest.waitFor({ state: 'detached' })
    await start.waitFor()
    await page.waitForFunction(() => {
      const el = document.querySelector('.transcript')
      return el.scrollHeight - el.scrollTop - el.clientHeight < 2
    })
    await scrub()
    await checkJumpPositions()
    await latest.focus()
    await page.waitForTimeout(3300)
    assert.ok(await latest.isVisible())
    await pane.focus()
    await latest.waitFor({ state: 'hidden', timeout: 1500 })
    stream({ delta: '\n\n静止期间追加' })
    await reply.getByText('静止期间追加', { exact: true }).waitFor()
    await page.waitForTimeout(200)
    assert.ok(await latest.isHidden())
    await scrollUp()
    await start.click({ timeout: 2000 })
    await latest.waitFor()
    assert.ok(Math.abs((await top()) - 8) < 2)
    await latest.click()
    await latest.waitFor({ state: 'detached' })
    stream({ delta: '\n\n跟随输出' })
    await reply.getByText('跟随输出', { exact: true }).waitFor()
    await page.waitForFunction(() => {
      const el = document.querySelector('.transcript')
      return el.scrollHeight - el.scrollTop - el.clientHeight < 2
    })
  })
})

test('transcript: malformed message metadata requests one snapshot only for the current subscription', async (t) => {
  await withWorkspaceFixture(async (ctx) => {
    const { page, sessionRow, controls } = ctx
    ctx.updateAttention(false, undefined, false)
    await loginWorkspace(ctx)
    await sessionRow('项目 A').locator('.thread-row').click()
    await page.getByText('项目 A 最近消息', { exact: true }).waitFor()
    const initial = controls.liveSelection.subscription
    const errors = []
    page.on('pageerror', (error) => errors.push(error.message))
    const frame = (payload) => [
      { id: 'turn', status: 'inProgress', items: [{ id: 'input-marker', type: 'userMessage', ...payload }] },
    ]
    const malformed = frame({ text: '[image]', imageLines: { length: 1 } })
    sendLiveFrame(controls, true, frame({ text: '消息 A', clientId: null, imageLines: null }))
    sendLiveFrame(controls, false, malformed, undefined, initial - 1)
    sendLiveFrame(controls, false, frame({ delta: 'B' }), undefined, initial)
    await page.getByText('消息 AB', { exact: true }).waitFor({ timeout: 3000 })
    assert.equal(controls.liveSelection.subscription, initial)

    sendLiveFrame(controls, false, malformed)
    await t.waitFor(() => assert.equal(controls.liveSelection.subscription, initial + 1), { timeout: 3000 })
    sendLiveFrame(controls, true, malformed)
    sendLiveFrame(controls, false, frame({ delta: '忽略' }))
    sendLiveFrame(controls, true, frame({ text: '重建 A', clientId: '', imageLines: [] }))
    sendLiveFrame(controls, false, frame({ delta: 'B' }))
    await page.getByText('重建 AB', { exact: true }).waitFor({ timeout: 3000 })
    assert.equal(controls.liveSelection.subscription, initial + 1)
    assert.equal(controls.mostSockets, 1)
    assert.deepEqual(errors, [])
    assert.equal(ctx.commandWrites.length, 0)
  })
})
