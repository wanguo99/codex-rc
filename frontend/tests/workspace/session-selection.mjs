import assert from 'node:assert/strict'
import test from 'node:test'
import { withWorkspaceFixture } from './fixture.mjs'
import { loginWorkspace } from './login.mjs'
import { sendLiveFrame } from '../live-transcript.mjs'

test('session touch: swipe from avatar scrolls, hold text to reorder', async (t) => {
  await withWorkspaceFixture(
    async (ctx) => {
      const { page, sessionRow } = ctx
      if (page.context().browser().browserType().name() !== 'chromium') return t.skip('Chromium CDP')
      page.setDefaultTimeout(5000)
      ctx.updateAttention(false, undefined, false)
      await loginWorkspace(ctx)
      const client = await page.context().newCDPSession(page)
      const touch = (type, x, y) =>
        client.send('Input.dispatchTouchEvent', { type, touchPoints: x ? [{ x, y }] : [] })
      const source = sessionRow('项目 A')
      await source.waitFor()
      const avatar = source.locator('.avatar')
      const list = page.getByRole('complementary', { name: '会话列表' })
      const scroll = await avatar.evaluateHandle((el) => {
        while (el && !/auto|scroll/.test(getComputedStyle(el).overflowY)) el = el.parentElement
        el.style.maxHeight = '125px'
        return el
      })
      await avatar.scrollIntoViewIfNeeded()
      const pos = await avatar.boundingBox()
      const top = await scroll.evaluate((el) => el.scrollTop)
      await touch('touchStart', pos.x + 10, pos.y + 20)
      await touch('touchMove', pos.x + 10, pos.y - 25)
      await touch('touchMove', pos.x + 10, pos.y - 55)
      await touch('touchEnd')
      await page.waitForFunction(([el, y]) => el.scrollTop > y, [scroll, top])
      await list.waitFor()
      assert.equal(await page.locator('.session-dragging').count(), 0)
      const drawer = page.getByRole('dialog', { name: '导航侧栏' })
      const middle = await scroll.evaluate((el) => el.getBoundingClientRect().top + 60)
      await touch('touchStart', 75, middle)
      await touch('touchMove', 140, middle)
      await touch('touchMove', 230, middle)
      await touch('touchEnd')
      await drawer.waitFor()
      await page.locator('.rail-scrim').click({ position: { x: 345, y: 220 } })
      await drawer.waitFor({ state: 'hidden' })
      assert.ok((await scroll.evaluate((el) => el.scrollTop)) > 0)
      await scroll.evaluate((el) => {
        el.style.maxHeight = ''
        el.scrollTop = 0
      })
      const text = await source.locator('.thread-text').boundingBox()
      const dest = await sessionRow('辅助项目').boundingBox()
      await touch('touchStart', text.x + 15, text.y + 10)
      await page.locator('.session-dragging').waitFor()
      const preview = page.locator('.drag-preview')
      const start = await preview.boundingBox()
      const y = dest.y + dest.height - 10
      await touch('touchMove', text.x + 23, y)
      await page.waitForFunction(
        ([x, y]) => {
          const box = document.querySelector('.drag-preview').getBoundingClientRect()
          return Math.abs(box.x - x) < 2 && Math.abs(box.y - y) < 2
        },
        [start.x + 8, start.y + y - text.y - 10],
      )
      assert.ok((await page.locator('[data-drag-slot]').boundingBox()).y > start.y)
      await page.waitForFunction(
        (top) =>
          [...document.querySelectorAll('.thread-entry')]
            .find((el) => el.textContent.includes('辅助项目'))
            .getBoundingClientRect().top <
          top - 10,
        dest.y,
      )
      await touch('touchEnd')
      await page.waitForFunction(
        () => document.querySelector('select[aria-label="会话排序"]').value === 'manual',
      )
      await list.waitFor()
      await source.locator('.thread-row').tap()
      await page.getByLabel('会话消息输入', { exact: true }).waitFor()
    },
    { hasTouch: true, viewport: { width: 390, height: 740 } },
  )
})

test('session slots: neighbours move successively on drag and reversal', async () => {
  await withWorkspaceFixture(async (ctx) => {
    const { page, b, created, deviceFilter } = ctx
    page.setDefaultTimeout(5000)
    ctx.updateAttention(false, undefined, false)
    for (let i = 1; i <= 3; i++)
      created.push({ target: 'west', thread: { ...b, id: 'drag-' + i, title: '排序 ' + i } })
    await loginWorkspace(ctx, { expectedRows: 6 })
    await deviceFilter.selectOption('west')
    const rows = page.locator('.thread-list .thread-entry')
    await rows.nth(3).waitFor()
    const boxes = await rows.evaluateAll((nodes) =>
      nodes.slice(0, 4).map((n) => n.getBoundingClientRect().toJSON()),
    )
    const ids = await rows.evaluateAll((nodes) => nodes.slice(0, 4).map((n) => n.dataset.threadId))
    const x = boxes[0].x + 75
    await page.mouse.move(x, boxes[0].y + 20)
    await page.mouse.down()
    for (const to of [1, 2, 1, 0, 1, 2]) {
      await page.mouse.move(x, boxes[to].y + 18, { steps: 4 })
      await page.locator('[data-drag-slot]').waitFor()
      await page.evaluate(() =>
        Promise.all(
          document
            .querySelector('.sorting-rows')
            .getAnimations({ subtree: true })
            .filter((a) => a.effect.getTiming().duration === 190)
            .map((a) => a.finished),
        ),
      )
      const order = await rows.evaluateAll((nodes) =>
        nodes
          .slice(0, 4)
          .sort((a, b) => a.getBoundingClientRect().top - b.getBoundingClientRect().top)
          .map((n) => n.dataset.threadId),
      )
      const expected = ids.slice()
      expected.splice(to, 0, expected.shift())
      assert.deepEqual(order, expected)
    }
    const gate = Promise.withResolvers()
    await page.route('**/targets/west/preferences', async (route) => {
      if (route.request().method() === 'PATCH') await gate.promise
      await route.fallback()
    })
    await page.route('**/targets/west/threads/*/transcript?*', (route) => {
      const threadId = new URL(route.request().url()).pathname.split('/')[6]
      return route.fulfill({
        json: {
          targetId: 'west',
          epoch: ctx.versions.west.epoch,
          threadId,
          nextCursor: null,
          turns: [
            {
              id: 'turn',
              status: 'completed',
              items: [{ id: 'reply', type: 'agentMessage', text: '正文 ' + threadId }],
            },
          ],
        },
      })
    })
    const titles = await rows.locator('.session-title-text').allTextContents()
    const verify = async (i) => {
      const row = rows.nth(i)
      const id = await row.getAttribute('data-thread-id')
      await row.locator('.thread-row').click()
      await page.getByRole('heading', { name: titles[ids.indexOf(id)], exact: true }).waitFor()
      await page.getByText('正文 ' + id, { exact: true }).waitFor()
      assert.equal(await page.locator('.transcript .message.agent').count(), 1)
    }
    try {
      await page.mouse.up()
      assert.equal(await rows.nth(2).getAttribute('data-thread-id'), ids[0])
      await verify(2)
      await verify(0)
    } finally {
      gate.resolve()
    }
    await page.waitForFunction(() => document.querySelector('.thread-row.row-reorderable'))
    await verify(1)
    await verify(2)
  })
})

test('chat: first execution panel follows a snapshot arriving before the lazy component', async () => {
  await withWorkspaceFixture(async (ctx) => {
    const { page, sessionRow, controls, a } = ctx
    ctx.updateAttention(false, undefined, false)
    a.status = 'active'
    a.activeTurnId = 'turn'
    await loginWorkspace(ctx)
    await sessionRow('项目 A').locator('.thread-row').click()
    await page.locator('.transcript .message').first().waitFor()
    const gate = Promise.withResolvers()
    await page.route('**/TurnActivity-*.js', async (route) => {
      await gate.promise
      await route.continue()
    })
    const output = Array.from({ length: 60 }, (_, i) => '合成执行输出 ' + i).join('\n')
    try {
      await page.getByRole('switch', { name: '实时执行记录' }).click()
      for (let i = 0; !controls.liveSelection?.activity && i < 60; i++) await page.waitForTimeout(50)
      assert.ok(controls.liveSelection?.activity)
      sendLiveFrame(
        controls,
        true,
        [
          {
            id: 'turn',
            status: 'inProgress',
            items: [{ id: 'first-stream', type: 'agentMessage', status: 'inProgress', text: '首帧已到达' }],
          },
        ],
        {
          turnId: 'turn',
          items: [
            { id: 'live-command', type: 'commandExecution', text: '合成命令', status: 'inProgress', output },
          ],
        },
      )
      await page.getByText('首帧已到达', { exact: true }).waitFor({ timeout: 5000 })
    } finally {
      gate.resolve()
    }
    const panel = page.locator('.activity-scroll')
    await panel.getByText(/合成执行输出 59/).waitFor({ timeout: 5000 })
    await panel.getByText('完整合成输出', { exact: true }).waitFor({ timeout: 5000 })
    const remaining = await panel.evaluate((el) => el.scrollHeight - el.clientHeight - el.scrollTop)
    assert.ok(remaining <= 2, 'distance from newest output: ' + remaining)
  })
})

test('session slots: dragging across another device keeps its slot and opens the correct shared ID', async () => {
  await withWorkspaceFixture(async (ctx) => {
    const { page, sessionRow, b } = ctx
    page.setDefaultTimeout(5000)
    ctx.updateAttention(false, undefined, false)
    b.lastInputAt = 20
    await loginWorkspace(ctx)
    const row = (name) => sessionRow(name).locator('.thread-row')
    const center = async (name) => {
      const box = await row(name).boundingBox()
      return [box.x + 60, box.y + box.height / 2]
    }
    const start = await center('项目 A')
    const middle = await center('项目 B')
    const end = await center('辅助项目')
    assert.ok(start[1] < middle[1] && middle[1] < end[1])
    await page.mouse.move(...start)
    await page.mouse.down()
    await page.mouse.move(...end, { steps: 8 })
    await page.evaluate(() =>
      Promise.all(
        document
          .querySelector('.sorting-rows')
          .getAnimations({ subtree: true })
          .filter((a) => a.effect.getTiming().duration === 190)
          .map((a) => a.finished),
      ),
    )
    assert.deepEqual(await center('项目 B'), middle)
    await page.mouse.up()
    assert.deepEqual(await center('项目 B'), middle)
    for (const name of ['项目 B', '项目 A']) {
      await row(name).click()
      await page.getByRole('heading', { name, exact: true }).waitFor()
      await page.getByText(name + ' 最近消息', { exact: true }).waitFor()
    }
  })
})
