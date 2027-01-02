import assert from 'node:assert/strict'
import test from 'node:test'
import { withWorkspaceFixture } from './fixture.mjs'
import { loginWorkspace } from './login.mjs'
import { sendLiveFrame } from '../live-transcript.mjs'

function rowPaint(entry) {
  return entry.evaluate((el) => {
    const { dataset } = document.documentElement
    const previous = dataset.theme
    try {
      return ['light', 'dark'].map((theme) => {
        dataset.theme = theme
        return [el, el.querySelector('.thread-row')].map((node) => {
          const { backgroundColor, borderColor, boxShadow } = getComputedStyle(node)
          return {
            backgroundColor,
            borderColor,
            boxShadow,
            stripe: getComputedStyle(node, '::before').content,
          }
        })
      })
    } finally {
      if (previous === undefined) delete dataset.theme
      else dataset.theme = previous
    }
  })
}

for (const mobile of [false, true]) {
  test(`session list: only the open chat stays highlighted across pinned and ordinary rows on ${mobile ? 'mobile' : 'desktop'}`, () =>
    withWorkspaceFixture(
      async (ctx) => {
        const { page, sessionRow, preferences, a, b } = ctx
        page.setDefaultTimeout(5000)
        ctx.updateAttention(false, undefined, false)
        preferences.east.data.pins = [a.id]
        a.status = 'active'
        b.lastAgentVersion = 'a'.repeat(24)
        await loginWorkspace(ctx)
        const pinned = sessionRow('项目 A')
        const ordinary = sessionRow('项目 B')
        await pinned.getByTitle('已置顶').waitFor()
        await ordinary.getByLabel('未读消息').waitFor()
        const pinStyle = await rowPaint(pinned)
        const normalStyle = await rowPaint(ordinary)
        for (const i of [0, 1])
          assert.notEqual(pinStyle[i][0].backgroundColor, normalStyle[i][0].backgroundColor)

        for (const title of ['项目 A', '项目 B']) {
          const row = sessionRow(title).locator('.thread-row')
          if (mobile) await row.tap()
          else await row.click()
          await page.getByText(title + ' 最近消息', { exact: true }).waitFor()
          assert.equal(await row.getAttribute('aria-current'), 'true')
          assert.equal(await page.locator('.thread-row[aria-current=true]').count(), 1)
          if (mobile) {
            await page.getByTitle('返回会话列表', { exact: true }).tap()
            await row.waitFor()
          } else await page.mouse.move(0, 0)
          const isPinned = title === '项目 A'
          const current = isPinned ? pinned : ordinary
          const initial = isPinned ? pinStyle : normalStyle
          const highlight = await rowPaint(current)
          for (const i of [0, 1]) {
            assert.notEqual(highlight[i][0].backgroundColor, initial[i][0].backgroundColor)
            assert.match(highlight[i][0].boxShadow, /inset/)
          }
          assert.deepEqual(await rowPaint(isPinned ? ordinary : pinned), isPinned ? normalStyle : pinStyle)
          if (!mobile) {
            await row.hover()
            assert.deepEqual(await rowPaint(current), highlight)
            await page.mouse.move(0, 0)
          }
          await pinned.locator('.session-avatar-status.running').waitFor()
          if (title === '项目 A') await ordinary.getByLabel('未读消息').waitFor()
        }

        if (!mobile) {
          const row = ordinary.locator('.thread-row')
          const beforeReload = await rowPaint(ordinary)
          await page.reload()
          await page.getByText('项目 B 最近消息', { exact: true }).waitFor()
          assert.equal(await row.getAttribute('aria-current'), 'true')
          assert.deepEqual(await rowPaint(ordinary), beforeReload)
          await page.keyboard.press('Tab')
          await row.focus()
          assert.ok(
            await row.evaluate(
              (el) => el.matches(':focus-visible') && getComputedStyle(el).outlineStyle !== 'none',
            ),
          )
        }
        await page.getByRole('button', { name: '批量管理', exact: true }).click()
        for (const entry of [pinned, ordinary]) {
          const checkbox = entry.getByRole('checkbox')
          await checkbox.check()
          if (!mobile) await page.mouse.move(0, 0)
          const checked = await rowPaint(entry)
          await checkbox.uncheck()
          if (!mobile) await page.mouse.move(0, 0)
          const cleared = await rowPaint(entry)
          for (const i of [0, 1]) {
            assert.notEqual(checked[i][0].backgroundColor, cleared[i][0].backgroundColor)
            assert.equal(checked[i][0].boxShadow.includes('inset'), entry === ordinary)
          }
        }
      },
      mobile ? { hasTouch: true, viewport: { width: 390, height: 844 } } : {},
    ))
}

async function waitForOrder(page, titles) {
  await page.waitForFunction((expected) => {
    const rows = document.querySelectorAll('.thread-list .thread-entry .session-title-text')
    return expected.length === rows.length && expected.every((name, i) => rows[i].textContent.trim() === name)
  }, titles)
}

function assertSavedOrder(ctx, pinned, positions) {
  assert.equal(ctx.sessionOrderWrites.length, 1)
  const [order] = ctx.sessionOrderWrites
  assert.equal(order.pinned, pinned)
  assert.deepEqual(Object.fromEntries(order.targets.map((t) => [t.targetId, t.positions])), positions)
}

test('session touch: swipe from avatar scrolls, hold text to reorder pinned accounts after returning', async (t) => {
  await withWorkspaceFixture(
    async (ctx) => {
      const { page, sessionRow, a, b, preferences } = ctx
      if (page.context().browser().browserType().name() !== 'chromium') return t.skip('Chromium CDP')
      page.setDefaultTimeout(5000)
      ctx.updateAttention(false, undefined, false)
      b.lastInputAt = 20
      preferences.east.data.pins = [a.id]
      preferences.west.data.pins = [b.id]
      await loginWorkspace(ctx)
      const client = await page.context().newCDPSession(page)
      const touch = (type, x, y) =>
        client.send('Input.dispatchTouchEvent', { type, touchPoints: x ? [{ x, y }] : [] })
      const source = sessionRow('项目 A')
      await page.locator('.thread-entry.pinned').nth(1).waitFor()
      await waitForOrder(page, ['项目 A', '项目 B', '辅助项目'])
      // Shrinking the list and swiping can legitimately trigger the next
      // page. Load it explicitly so the post-drop count is deterministic.
      await page.getByRole('button', { name: /加载更多会话/ }).click()
      await sessionRow('历史项目').waitFor()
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
      await source.locator('.thread-row').tap()
      await page.getByText('项目 A 最近消息', { exact: true }).waitFor()
      await ctx.showSessionList()
      await source.locator('.thread-row.row-reorderable').waitFor()
      const text = await source.locator('.thread-text').boundingBox()
      const dest = await sessionRow('项目 B').boundingBox()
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
            .find((el) => el.textContent.includes('项目 B'))
            .getBoundingClientRect().top <
          top - 10,
        dest.y,
      )
      const [response] = await Promise.all([page.waitForResponse('**/session-order'), touch('touchEnd')])
      assert.equal(response.status(), 200)
      await page.waitForFunction(
        () => document.querySelector('select[aria-label="会话排序"]').value === 'manual',
      )
      await list.waitFor()
      await waitForOrder(page, ['项目 B', '项目 A', '辅助项目', '历史项目'])
      assertSavedOrder(ctx, true, { east: { shared: 1 }, west: { shared: 0 } })
      assert.deepEqual(preferences.east.data.pins, [a.id])
      assert.deepEqual(preferences.west.data.pins, [b.id])
      assert.equal(ctx.preferenceWrites.length, 0)
      await page.reload()
      await waitForOrder(page, ['项目 B', '项目 A', '辅助项目'])
      assert.equal(await page.getByLabel('会话排序', { exact: true }).inputValue(), 'manual')
      assert.equal(ctx.sessionOrderWrites.length, 1)
      await source.locator('.thread-row').tap()
      await page.getByLabel('会话消息输入', { exact: true }).waitFor()
      await page.getByText('项目 A 最近消息', { exact: true }).waitFor()
    },
    { hasTouch: true, viewport: { width: 390, height: 740 } },
  )
})

async function settleSlotAnimations(page) {
  // A move may queue a frame after the placeholder is first shown. Wait
  // for the slot animation from this move before reading row geometry.
  await page.evaluate(() => new Promise(requestAnimationFrame))
  await page.evaluate(() =>
    Promise.all(
      document
        .querySelector('.sorting-rows')
        .getAnimations({ subtree: true })
        .filter((a) => a.effect.getTiming().duration === 190)
        .map((a) => a.finished),
    ),
  )
}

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
      await settleSlotAnimations(page)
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
    await page.route('**/session-order', async (route) => {
      await gate.promise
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
    assert.equal(ctx.preferenceWrites.length, 0)
    assertSavedOrder(ctx, false, { west: { [ids[1]]: 0, [ids[2]]: 1, [ids[0]]: 2, [ids[3]]: 3 } })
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

test('session slots: dragging past another account moves its row and keeps identical IDs distinct', async () => {
  await withWorkspaceFixture(async (ctx) => {
    const { page, sessionRow, b } = ctx
    page.setDefaultTimeout(5000)
    ctx.updateAttention(false, undefined, false)
    b.lastInputAt = 20
    await loginWorkspace(ctx)
    const row = (name) => sessionRow(name).locator('.thread-row')
    await row('项目 A').click()
    await page.getByText('项目 A 最近消息', { exact: true }).waitFor()
    await page.locator('.thread-row.row-reorderable').nth(2).waitFor()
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
    await settleSlotAnimations(page)
    assert.ok((await center('项目 B'))[1] < middle[1] - 10)
    const gate = Promise.withResolvers()
    await page.route('**/session-order', async (route) => {
      await gate.promise
      await route.fallback()
    })
    const response = page.waitForResponse('**/session-order')
    try {
      await page.mouse.up()
      await waitForOrder(page, ['项目 B', '辅助项目', '项目 A'])
      await row('项目 B').press('ArrowDown')
      assert.equal(await row('项目 A').getAttribute('aria-current'), 'true')
    } finally {
      gate.resolve()
    }
    assert.equal((await response).status(), 200)
    await page.locator('.thread-row.row-reorderable').nth(2).waitFor()
    await waitForOrder(page, ['项目 B', '辅助项目', '项目 A'])
    assertSavedOrder(ctx, false, { east: { 'auxiliary-id': 1, shared: 2 }, west: { shared: 0 } })
    assert.equal(ctx.preferenceWrites.length, 0)
    await page.reload()
    await waitForOrder(page, ['项目 B', '辅助项目', '项目 A'])
    for (const name of ['项目 B', '项目 A']) {
      await row(name).click()
      await page.getByRole('heading', { name, exact: true }).waitFor()
      await page.getByText(name + ' 最近消息', { exact: true }).waitFor()
      await ctx.controls.waitForLiveSelection(name === '项目 A' ? 'east' : 'west', 'shared')
    }
    assert.equal(ctx.sessionOrderWrites.length, 1)
  })
})

test('session slots: the open row can be dragged across accounts during a slow read receipt', async () => {
  await withWorkspaceFixture(async (ctx) => {
    const { page, sessionRow, a, b, preferences } = ctx
    page.setDefaultTimeout(5000)
    ctx.updateAttention(false, undefined, false)
    a.lastAgentVersion = 'c'.repeat(24)
    b.lastInputAt = 20
    const gate = Promise.withResolvers()
    await page.route('**/targets/east/preferences', async (route) => {
      if (route.request().method() === 'PATCH') await gate.promise
      await route.fallback()
    })
    await loginWorkspace(ctx)
    const source = sessionRow('项目 A').locator('.thread-row')
    const revision = preferences.east.revision
    try {
      await Promise.all([
        page.waitForRequest(
          (request) => request.url().endsWith('/targets/east/preferences') && request.method() === 'PATCH',
        ),
        source.click(),
      ])
      assert.equal(await source.getAttribute('aria-current'), 'true')
      await source.dragTo(sessionRow('项目 B'))
      await page.locator('.thread-row.row-reorderable').first().waitFor({ state: 'detached' })
      assert.equal(ctx.sessionOrderWrites.length, 0)
    } finally {
      gate.resolve()
    }
    await waitForOrder(page, ['项目 B', '项目 A', '辅助项目'])
    await page.locator('.thread-row.row-reorderable').nth(2).waitFor()
    assertSavedOrder(ctx, false, { east: { shared: 1, 'auxiliary-id': 2 }, west: { shared: 0 } })
    const target = ctx.sessionOrderWrites[0].targets.find((t) => t.targetId === 'east')
    assert.equal(target.revision, revision + 1)
    assert.equal(preferences.east.data.seen[a.id], a.lastAgentVersion)
    assert.equal(await source.getAttribute('aria-current'), 'true')
  })
})

test('session slots: opening unread before a cross-account save finishes marks it once after returning', async () => {
  await withWorkspaceFixture(
    async (ctx) => {
      const { page, sessionRow, a, b, preferenceWrites, preferences } = ctx
      page.setDefaultTimeout(5000)
      ctx.updateAttention(false, undefined, false)
      a.lastAgentVersion = 'a'.repeat(24)
      b.lastAgentVersion = 'b'.repeat(24)
      b.lastInputAt = 20
      await loginWorkspace(ctx)
      const east = sessionRow('项目 A')
      const west = sessionRow('项目 B')
      const unread = (row) => row.getByLabel('未读消息')
      await unread(east).waitFor()
      await unread(west).waitFor()
      await page.locator('.thread-row.row-reorderable').nth(2).waitFor()
      const revision = preferences.west.revision
      const gate = Promise.withResolvers()
      await page.route('**/session-order', async (route) => {
        await gate.promise
        await route.fallback()
      })
      try {
        await Promise.all([page.waitForRequest('**/session-order'), east.locator('.thread-row').dragTo(west)])
        await waitForOrder(page, ['项目 B', '项目 A', '辅助项目'])
        await west.locator('.thread-row').tap()
        await page.getByText('项目 B 最近消息', { exact: true }).waitFor()
        await ctx.showSessionList()
        assert.equal(preferenceWrites.length, 0)
      } finally {
        gate.resolve()
      }
      await unread(west).waitFor({ state: 'detached' })
      await unread(east).waitFor()
      assertSavedOrder(ctx, false, { east: { shared: 1, 'auxiliary-id': 2 }, west: { shared: 0 } })
      assert.equal(preferenceWrites.length, 1)
      const [{ target, body }] = preferenceWrites
      assert.equal(target, 'west')
      assert.equal(body.revision, revision + 1)
      assert.deepEqual(body.data.seen, { [b.id]: b.lastAgentVersion })
      assert.deepEqual(preferences.east.data.seen, {})
      await page.reload()
      await waitForOrder(page, ['项目 B', '项目 A', '辅助项目'])
      await unread(east).waitFor()
      assert.equal(await unread(west).count(), 0)
      assert.equal(preferenceWrites.length, 1)
    },
    { hasTouch: true, viewport: { width: 390, height: 844 } },
  )
})

test('session slots: first filtered move preserves a hidden legacy row after reload', async () => {
  await withWorkspaceFixture(async (ctx) => {
    const { page, preferences, sessionRow, deviceFilter, statusFilter, b, created, row } = ctx
    page.setDefaultTimeout(5000)
    ctx.updateAttention(false, undefined, false)
    const middle = row('middle', '中间项')
    const end = row('end', '尾项')
    b.status = end.status = 'active'
    created.push({ target: 'west', thread: middle }, { target: 'west', thread: end })
    preferences.west.data.manualOrder = [b.id, middle.id, end.id]
    await loginWorkspace(ctx, { expectedRows: 5 })
    await page.getByLabel('会话排序', { exact: true }).selectOption('manual')
    await deviceFilter.selectOption('west')
    await waitForOrder(page, ['项目 B', '中间项', '尾项'])
    await statusFilter.selectOption('active')
    await waitForOrder(page, ['项目 B', '尾项'])
    const [response] = await Promise.all([
      page.waitForResponse('**/session-order'),
      sessionRow('项目 B').locator('.thread-row').press('ArrowDown'),
    ])
    assert.equal(response.status(), 200)
    await waitForOrder(page, ['尾项', '项目 B'])
    assertSavedOrder(ctx, false, { west: { [end.id]: 0, [b.id]: 1 } })
    assert.deepEqual(preferences.west.data.manualOrder, [end.id, middle.id, b.id])
    assert.deepEqual(preferences.west.manualRanks, { [end.id]: 0, [b.id]: 1 })
    await statusFilter.selectOption('all')
    await deviceFilter.selectOption('west')
    await waitForOrder(page, ['尾项', '中间项', '项目 B'])
    await page.reload()
    await deviceFilter.selectOption('west')
    await waitForOrder(page, ['尾项', '中间项', '项目 B'])
    assert.equal(ctx.sessionOrderWrites.length, 1)
  })
})

test('session slots: filtered keyboard reorder keeps ranks outside the selected device', async () => {
  await withWorkspaceFixture(async (ctx) => {
    const { page, preferences, sessionRow, deviceFilter, a, a2, b } = ctx
    page.setDefaultTimeout(5000)
    ctx.updateAttention(false, undefined, false)
    preferences.east.manualRanks = { [a.id]: 0, hidden: 2, [a2.id]: 3 }
    preferences.east.data.manualOrder = [a.id, 'hidden', a2.id]
    preferences.west.manualRanks = { [b.id]: 1 }
    await loginWorkspace(ctx)
    await page.getByLabel('会话排序', { exact: true }).selectOption('manual')
    await waitForOrder(page, ['项目 A', '项目 B', '辅助项目'])
    await deviceFilter.selectOption('east')
    await waitForOrder(page, ['项目 A', '辅助项目'])
    const [response] = await Promise.all([
      page.waitForResponse('**/session-order'),
      sessionRow('项目 A').locator('.thread-row').press('ArrowDown'),
    ])
    assert.equal(response.status(), 200)
    await waitForOrder(page, ['辅助项目', '项目 A'])
    assertSavedOrder(ctx, false, { east: { [a2.id]: 0, [a.id]: 1 } })
    assert.deepEqual(preferences.east.data.manualOrder, [a2.id, 'hidden', a.id])
    assert.deepEqual(preferences.east.manualRanks, { [a2.id]: 0, hidden: 2, [a.id]: 3 })
    assert.equal(ctx.preferenceWrites.length, 0)
    assert.equal(preferences.west.revision, 0)
    await deviceFilter.selectOption('')
    await waitForOrder(page, ['辅助项目', '项目 B', '项目 A'])
    await page.reload()
    await waitForOrder(page, ['辅助项目', '项目 B', '项目 A'])
  })
})

test('session slots: mixed temporary moves stay in memory and read-only accounts keep their slots', async () => {
  await withWorkspaceFixture(async (ctx) => {
    const { page, preferences, sessionRow, b, versions, publish } = ctx
    page.setDefaultTimeout(5000)
    ctx.updateAttention(false, undefined, false)
    b.lastInputAt = 20
    const west = preferences.west
    preferences.west = { ...west, writable: false, scope: null }
    versions.west.preferencesRevision = 1
    await loginWorkspace(ctx)
    const row = (name) => sessionRow(name).locator('.thread-row')
    await page.locator('.thread-row.row-reorderable').nth(2).waitFor()
    await row('项目 A').dragTo(sessionRow('项目 B'))
    await page.getByText('手动排序仅在本次连接中保留。', { exact: true }).waitFor()
    await waitForOrder(page, ['项目 B', '项目 A', '辅助项目'])
    assert.equal(ctx.sessionOrderWrites.length, 0)
    assert.equal(ctx.preferenceWrites.length, 0)

    // Once verified with read-only access, the temporary order must be discarded.
    preferences.west = { ...west, writable: false }
    versions.west.preferencesRevision = 2
    const verified = page.waitForResponse('**/targets/west/preferences', { timeout: 12000 })
    publish()
    await verified
    await waitForOrder(page, ['项目 A', '项目 B', '辅助项目'])
    assert.equal(await sessionRow('项目 B').locator('.thread-row.row-reorderable').count(), 0)
    const [saved] = await Promise.all([
      page.waitForResponse('**/session-order'),
      row('项目 A').press('ArrowDown'),
    ])
    assert.equal(saved.status(), 200)
    await page.locator('.thread-row.row-reorderable').nth(1).waitFor()
    await waitForOrder(page, ['辅助项目', '项目 B', '项目 A'])
    assertSavedOrder(ctx, false, { east: { 'auxiliary-id': 0, shared: 1 } })
    assert.equal(ctx.preferenceWrites.length, 0)
    await page.reload()
    await waitForOrder(page, ['辅助项目', '项目 B', '项目 A'])
  })
})

test('session slots: a stale account revision reloads both targets without replaying the drag', async () => {
  await withWorkspaceFixture(async (ctx) => {
    const { page, preferences, sessionRow, b } = ctx
    page.setDefaultTimeout(5000)
    ctx.updateAttention(false, undefined, false)
    b.lastInputAt = 20
    await loginWorkspace(ctx)
    await page.locator('.thread-row.row-reorderable').nth(2).waitFor()
    await waitForOrder(page, ['项目 A', '项目 B', '辅助项目'])
    const sort = page.getByLabel('会话排序', { exact: true })
    const originalSort = await sort.inputValue()
    // Another client has updated only the destination. No target should be written.
    preferences.west.revision++
    const before = structuredClone(preferences)
    const [conflict] = await Promise.all([
      page.waitForResponse('**/session-order'),
      ...['east', 'west'].map((target) =>
        page.waitForResponse(
          (r) => r.url().endsWith('/targets/' + target + '/preferences') && r.request().method() === 'GET',
        ),
      ),
      sessionRow('项目 A').locator('.thread-row').dragTo(sessionRow('项目 B')),
    ])
    assert.equal(conflict.status(), 409)
    await waitForOrder(page, ['项目 A', '项目 B', '辅助项目'])
    assert.equal(await sort.inputValue(), originalSort)
    assert.deepEqual(preferences, before)
    assertSavedOrder(ctx, false, { east: { shared: 1, 'auxiliary-id': 2 }, west: { shared: 0 } })
    assert.equal(ctx.preferenceWrites.length, 0)
    await page.reload()
    await waitForOrder(page, ['项目 A', '项目 B', '辅助项目'])
    assert.equal(ctx.sessionOrderWrites.length, 1)
  })
})

test('W09-112/118: a burst measures only displaced rows, Escape cancels the queued frame without a write', async () => {
  await withWorkspaceFixture(async (ctx) => {
    const { page, b, created, deviceFilter } = ctx
    ctx.updateAttention(false, undefined, false)
    for (let i = 0; i < 30; i++)
      created.push({ target: 'west', thread: { ...b, id: 'frame-' + i, title: '移位 ' + i } })
    await loginWorkspace(ctx, { expectedRows: 33 })
    await deviceFilter.selectOption('west')
    const rows = page.locator('.thread-list .thread-entry')
    await rows.nth(30).waitFor()
    const [source, second, third] = await rows.evaluateAll((nodes) => {
      const first = nodes[0].querySelector('.thread-row')
      first.addEventListener(
        'pointerdown',
        (e) => {
          first.dataset.dragTestPointer = String(e.pointerId)
        },
        { once: true },
      )
      return nodes.slice(0, 3).map((n) => n.getBoundingClientRect().toJSON())
    })
    const x = source.x + 75
    await page.mouse.move(x, source.y + 20)
    await page.mouse.down()
    await page.mouse.move(x, second.y + 20)
    await page.waitForFunction(() => document.querySelector('[data-drag-slot]')?.style.order === '1')
    const result = await rows.first().evaluate(
      async (row, { x, y1, y2 }) => {
        const el = row.querySelector('.thread-row')
        const measures = new Set()
        let count = 0
        const measure = Element.prototype.getBoundingClientRect
        Element.prototype.getBoundingClientRect = function () {
          if (this.classList.contains('thread-entry')) {
            measures.add(this)
            count++
          }
          return measure.call(this)
        }
        const move = (y) =>
          el.dispatchEvent(
            new PointerEvent('pointermove', {
              pointerId: Number(el.dataset.dragTestPointer),
              isPrimary: true,
              clientX: x,
              clientY: y,
            }),
          )
        try {
          for (let i = 0; i < 32; i++) move(i % 2 ? y2 : y1)
          const before = count
          await new Promise(requestAnimationFrame)
          const order = row.style.order
          const moved = count
          move(y1)
          document.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape' }))
          await new Promise(requestAnimationFrame)
          return { before, moved, count, rows: measures.size, order }
        } finally {
          Element.prototype.getBoundingClientRect = measure
        }
      },
      { x, y1: second.y + 20, y2: third.y + 20 },
    )
    assert.equal(result.before, 0)
    assert.equal(result.rows, 3)
    assert.ok(result.moved === 3 || result.moved === 6)
    assert.equal(result.count, result.moved)
    assert.equal(result.order, '2')
    await page.mouse.up()
    assert.equal(await page.locator('[data-drag-slot],.drag-preview,.sorting-rows').count(), 0)
    assert.ok(await rows.evaluateAll((nodes) => nodes.every((row) => !row.style.order)))
    assert.equal(ctx.sessionOrderWrites.length, 0)
  })
})

for (const [single, stub] of [
  [false, false],
  [true, false],
  [false, true],
]) {
  test(
    'H114: ' +
      (stub ? 'placeholder' : 405) +
      ' reloads ' +
      (single ? 'only filtered target' : 'both participants') +
      ' once and never replays',
    async () => {
      await withWorkspaceFixture(async (ctx) => {
        const { page, sessionRow, b, deviceFilter, preferences } = ctx
        ctx.updateAttention(false, undefined, false)
        b.lastInputAt = 20
        await loginWorkspace(ctx)
        await page.locator('.thread-row.row-reorderable').nth(2).waitFor()
        if (single) await deviceFilter.selectOption('east')
        const order = single ? ['项目 A', '辅助项目'] : ['项目 A', '项目 B', '辅助项目']
        await waitForOrder(page, order)
        const sort = page.getByLabel('会话排序', { exact: true })
        const initial = await sort.inputValue()
        const before = structuredClone(preferences)
        const writes = [],
          reads = []
        page.on('request', (request) => {
          if (!writes.length || request.method() !== 'GET') return
          const match = new URL(request.url()).pathname.match(/\/targets\/([^/]+)\/preferences$/)
          if (match) reads.push(match[1])
        })
        await page.route('**/session-order', async (route) => {
          const request = route.request()
          assert.equal(request.method(), 'PATCH')
          writes.push(request.postDataJSON())
          return route.fulfill(
            stub
              ? { status: 200, headers: { 'X-RC-Stub': 'true' }, json: [] }
              : { status: 405, json: { detail: 'Method Not Allowed' } },
          )
        })
        await sessionRow('项目 A').locator('.thread-row').press('ArrowDown')
        await page.getByRole('status').filter({ hasText: '当前服务不支持保存该偏好' }).waitFor()
        await waitForOrder(page, order)
        assert.equal(await sort.inputValue(), initial)
        assert.deepEqual(reads.sort(), single ? ['east'] : ['east', 'west'])
        assert.equal(writes.length, 1)
        assert.equal(writes[0].pinned, false)
        assert.deepEqual(
          Object.fromEntries(writes[0].targets.map((t) => [t.targetId, t.positions])),
          single
            ? { east: { shared: 1, 'auxiliary-id': 0 } }
            : { east: { shared: 1, 'auxiliary-id': 2 }, west: { shared: 0 } },
        )
        assert.deepEqual(preferences, before)
        assert.equal(ctx.preferenceWrites.length, 0)
        assert.equal(ctx.sessionOrderWrites.length, 0)
      })
    },
  )
}

test('W08-073/074/134 W09-156/157 keyboard selection and hover keep the active row distinct', () =>
  withWorkspaceFixture(async (ctx) => {
    const { page, sessionRow, preferences, a, b, controls, versions } = ctx
    page.setDefaultTimeout(6000)
    ctx.updateAttention(false, undefined, false)
    preferences.east.data.pins = [a.id]
    await loginWorkspace(ctx)
    const pinned = sessionRow('项目 A')
    const ordinary = sessionRow('项目 B')
    await pinned.getByTitle('已置顶').waitFor()
    await page.mouse.move(0, 0)
    const pin = await rowPaint(pinned)
    const plain = await rowPaint(ordinary)
    async function hover(entry, before, selected) {
      await entry.locator('.thread-row').hover()
      const over = await rowPaint(entry)
      if (selected) assert.deepEqual(over, before)
      else for (const i of [0, 1]) assert.notEqual(over[i][0].backgroundColor, before[i][0].backgroundColor)
      await page.mouse.move(0, 0)
      assert.deepEqual(await rowPaint(entry), before)
      return over
    }
    assert.ok(await page.evaluate(() => matchMedia('(hover: hover)').matches))
    const normalHover = await hover(ordinary, plain, false)
    const pinHover = await hover(pinned, pin, false)
    for (const i of [0, 1]) assert.notEqual(normalHover[i][0].backgroundColor, pinHover[i][0].backgroundColor)
    await ordinary.locator('.thread-row').click()
    await page.getByText('项目 B 最近消息', { exact: true }).waitFor()
    await page.mouse.move(0, 0)
    for (const [entry, other, title, key, target, id, initial, restored] of [
      [pinned, ordinary, '项目 A', 'Enter', 'east', a.id, pin, plain],
      [ordinary, pinned, '项目 B', 'Space', 'west', b.id, plain, pin],
    ]) {
      const row = entry.locator('.thread-row')
      const previous = await rowPaint(other)
      await page.keyboard.press('Tab')
      await row.focus()
      assert.ok(
        await row.evaluate(
          (el) => el.matches(':focus-visible') && getComputedStyle(el).outlineStyle !== 'none',
        ),
      )
      assert.equal(await other.locator('.thread-row').getAttribute('aria-current'), 'true')
      assert.deepEqual(await rowPaint(other), previous)
      await page.keyboard.press(key)
      await page.getByText(title + ' 最近消息', { exact: true }).waitFor()
      await controls.waitForLiveSelection(target, id)
      assert.equal(controls.liveSelection.scope.epoch, versions[target].epoch)
      assert.ok(await page.getByRole('heading', { name: title, exact: true }).isVisible())
      assert.equal(await row.getAttribute('aria-current'), 'true')
      assert.equal(await page.locator('.thread-row[aria-current=true]').count(), 1)
      assert.deepEqual(await rowPaint(other), restored)
      const active = await rowPaint(entry)
      for (const i of [0, 1]) {
        assert.notEqual(active[i][0].backgroundColor, initial[i][0].backgroundColor)
        assert.match(active[i][0].boxShadow, /inset/)
      }
      await hover(entry, active, true)
    }
  }))
