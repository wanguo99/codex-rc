import assert from 'node:assert/strict'
import test from 'node:test'
import { withWorkspaceFixture } from './fixture.mjs'
import { loginWorkspace } from './login.mjs'
import { loggedIn } from './logged-in.mjs'
import {
  allSessionActions,
  assertMobileMenuPosition,
  commonSessionActions,
  openSessionActions,
  openSessionMenu,
  sessionActionList,
} from '../session-inspection.mjs'

test('accessibility: session inspection dialogs contain focus and return it to the opening control', async () => {
  await loggedIn(async ({ page, sessionRow, interactionWrites }) => {
    await sessionRow('项目 A').locator('.thread-row').click()
    await page.getByText('项目 A 最近消息', { exact: true }).waitFor()
    const more = page.getByRole('button', { name: '当前会话更多操作', exact: true })
    const header = page.locator('.chat-header')
    assert.equal(await header.getByRole('button', { name: /复制|查找|详情/ }).count(), 0)
    const desktop = await more.boundingBox()
    const menu = await openSessionMenu(page)
    const anchored = await menu.boundingBox()
    assert.ok(
      anchored.y >= desktop.y + desktop.height &&
        Math.abs(anchored.x + anchored.width - desktop.x - desktop.width) < 2,
    )
    const upper = sessionActionList(menu)
    async function checkDesktopPreview() {
      const expand = upper.getByRole('button', { name: '展开全部操作', exact: true, expanded: false })
      await expand.waitFor()
      const buttons = upper.locator('button.menu-action:visible')
      const compact = await buttons.evaluateAll((nodes) =>
        nodes.map((node) => {
          const { top, bottom } = node.getBoundingClientRect()
          return { name: node.innerText.trim(), top, bottom }
        }),
      )
      assert.deepEqual(
        compact.map((button) => button.name),
        ['置顶会话', '重命名', '会话勿扰', '复制会话 ID'],
      )
      assert.equal(compact[0].top, compact[1].top)
      assert.equal(compact[2].top, compact[3].top)
      assert.ok(compact[0].bottom <= compact[2].top)
      assert.ok(compact[2].bottom <= (await expand.boundingBox()).y)
    }
    async function checkCopyActions() {
      const resume = '复制终端恢复命令'
      const common = commonSessionActions(menu)
      await common.getByRole('button', { name: resume, exact: true }).waitFor()
      const actions = await allSessionActions(menu)
      for (const name of ['复制会话 ID', '查找消息', '会话详情', resume]) {
        const button = actions.getByRole('button', { name, exact: true })
        assert.ok(await button.isVisible(), name)
        assert.equal(await common.getByRole('button', { name, exact: true }).count(), Number(name === resume))
      }
    }
    await checkDesktopPreview()
    await checkCopyActions()
    await upper.getByRole('button', { name: '收起全部操作', exact: true, expanded: true }).click()
    await checkDesktopPreview()
    await menu.getByRole('button', { name: '关闭会话管理', exact: true }).press('Escape')
    await menu.waitFor({ state: 'detached' })
    assert.ok(await more.evaluate((node) => node === document.activeElement))
    const actions = await openSessionActions(page)
    const details = actions.getByRole('button', { name: '会话详情', exact: true })
    async function checkDialog(trigger, title, first, last, returnTo = trigger) {
      await trigger.press('Enter')
      const dialog = page.getByRole('dialog', { name: title, exact: true })
      const close = dialog.getByRole('button', { name: first, exact: true })
      await page.waitForFunction(
        (label) => document.activeElement?.getAttribute('aria-label') === label,
        first,
      )
      const end = dialog.getByRole(last.role, { name: last.name, exact: true })
      await close.press('Shift+Tab')
      assert.ok(await end.evaluate((node) => node === document.activeElement))
      await end.press('Tab')
      assert.ok(await close.evaluate((node) => node === document.activeElement))
      await close.press('Escape')
      await dialog.waitFor({ state: 'detached' })
      assert.ok(await returnTo.evaluate((node) => node === document.activeElement))
    }
    await checkDialog(details, '会话详情', '关闭会话详情', { role: 'button', name: '导出已加载消息' }, more)
    await openSessionActions(page)
    await actions.getByRole('button', { name: '查找消息', exact: true }).click()
    await page.getByRole('textbox', { name: '查找已加载消息', exact: true }).fill('合成')
    await checkDialog(
      page.getByRole('button', { name: '搜索更早历史', exact: true }),
      '搜索会话历史',
      '关闭历史搜索',
      { role: 'button', name: '开始搜索' },
    )
    await page.getByRole('textbox', { name: '查找已加载消息' }).press('Escape')
    assert.ok(await more.evaluate((node) => node === document.activeElement))
    await page.setViewportSize({ width: 320, height: 620 })
    await page.locator('.workspace.mobile-layout').waitFor()
    await openSessionMenu(page)
    await assertMobileMenuPosition(menu)
    await checkCopyActions()
    await menu.getByRole('button', { name: '关闭会话管理', exact: true }).click()
    assert.equal(interactionWrites.length, 0)
  })
})

test('chat: measuring the status bar preserves the execution switch and transcript scroll position', async () => {
  await withWorkspaceFixture(async (ctx) => {
    const { page, a, sessionRow, versions, publish } = ctx
    ctx.updateAttention(false, undefined, false)
    // Keep the fixed quota resets within their 5h/7d windows so the desktop row has a stable width.
    const now = 2_000_000_000 - 80 * 60
    Object.assign(a, { status: 'active', activeTurnId: 'turn', activeTurnStartedAt: now - 90 })
    await page.setViewportSize({ width: 1680, height: 800 })
    await loginWorkspace(ctx)
    await page.clock.setFixedTime(new Date(now * 1000))
    await sessionRow('项目 A').locator('.thread-row').click()
    await page.getByText('项目 A 最近消息', { exact: true }).waitFor()
    await page.locator('.quota-control').filter({ hasText: '75%' }).waitFor()
    const transcript = page.locator('.transcript')
    const fold = page.locator('.status-fold')
    const position = () =>
      transcript.evaluate(async (view) => {
        // Let both the scheduled width measurement and any resulting scroll event run.
        await new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve)))
        const button = view.querySelector('.execution-switch').getBoundingClientRect()
        const dot = document.querySelector('.working .processing-dot').getBoundingClientRect()
        return {
          remaining: view.scrollHeight - view.clientHeight - view.scrollTop,
          following: view.classList.contains('follow-latest'),
          gap: dot.top - button.bottom,
        }
      })
    const desktop = await position()
    assert.equal(await fold.count(), 0)
    assert.ok(Math.abs(desktop.remaining) <= 1 && desktop.following, JSON.stringify(desktop))
    a.contextRemainingPercent = 63
    versions.east.revision++
    publish()
    await page.locator('.context-control').filter({ hasText: '63%' }).waitFor()
    assert.deepEqual(await position(), desktop)

    await page.setViewportSize({ width: 390, height: 800 })
    await fold.click()
    await page.locator('.context-control').waitFor()
    const mobile = await position()
    assert.ok(Math.abs(mobile.remaining) <= 1 && mobile.following, JSON.stringify(mobile))
    // Request another measurement without actually changing the available space.
    const measure = () => page.evaluate(() => window.dispatchEvent(new Event('resize')))
    await measure()
    assert.deepEqual(await position(), mobile)
    await transcript.evaluate((view) => (view.scrollTop -= 150))
    const history = await position()
    assert.equal(history.following, false)
    await measure()
    assert.deepEqual(await position(), history)
  })
})

test('chat: searching loaded messages reveals offscreen blocks and keeps the selected scope', async () => {
  await loggedIn(async ({ page, sessionRow, commandWrites }) => {
    const turnId = 'long-loaded-turn'
    let paginatedTranscriptReads = 0
    await page.route('**/targets/east/threads/shared/transcript?*', (route) => {
      if (new URL(route.request().url()).searchParams.has('cursor')) paginatedTranscriptReads++
      return route.fulfill({
        json: {
          targetId: 'east',
          epoch: 'east-epoch',
          threadId: 'shared',
          turns: [
            {
              id: turnId,
              status: 'completed',
              items: Array.from({ length: 150 }, (_, index) => ({
                id: String(index),
                type: 'agentMessage',
                text:
                  (index === 0 || index === 149 ? '合成唯一标记 ' + index : '合成消息 ' + index) +
                  '。'.repeat(140),
              })),
            },
          ],
          nextCursor: null,
        },
      })
    })
    await page.route('**/targets/east/threads/shared/history-search', (route) =>
      route.fulfill({
        json: {
          matches: [{ turnId, itemId: '0', role: 'assistant', excerpt: '合成历史查找记录' }],
          scanned: 150,
          partialCount: 0,
          nextCursor: null,
          limitReached: false,
        },
      }),
    )
    await sessionRow('项目 A').locator('.thread-row').click()
    const first = page.getByText(/^合成唯一标记 0/)
    const last = page.getByText(/^合成唯一标记 149/)
    await last.waitFor()
    await first.waitFor({ state: 'detached' })
    const actions = await openSessionActions(page)
    await actions.getByRole('button', { name: '查找消息', exact: true }).click()
    const query = page.getByRole('textbox', { name: '查找已加载消息', exact: true })
    await query.fill('合成唯一标记')
    const position = page.locator('.message-search').getByRole('status')
    await position.getByText('2 / 2', { exact: true }).waitFor()
    await page.getByRole('button', { name: '下一个匹配' }).click()
    async function assertVisible(index) {
      await page.waitForFunction(
        (key) => {
          const viewport = document.querySelector('.transcript')
          const message = Array.from(viewport.querySelectorAll('[data-message-key]')).find(
            (node) => node.getAttribute('data-message-key') === key,
          )
          const box = message?.getBoundingClientRect()
          const area = viewport.getBoundingClientRect()
          return (
            box &&
            box.bottom > area.top &&
            box.top < area.bottom &&
            message.classList.contains('message-match')
          )
        },
        JSON.stringify([turnId, String(index)]),
      )
      assert.ok(await page.locator('.turn-placeholder').count())
    }
    await assertVisible(0)
    await position.getByText('1 / 2', { exact: true }).waitFor()
    await page.getByRole('button', { name: '上一个匹配' }).click()
    await assertVisible(149)
    await first.waitFor({ state: 'detached' })
    await page.getByRole('button', { name: '搜索更早历史', exact: true }).click()
    const dialog = page.getByRole('dialog', { name: '搜索会话历史', exact: true })
    await dialog.getByRole('button', { name: '开始搜索', exact: true }).click()
    await dialog.getByRole('button', { name: '定位已加载消息', exact: true }).click()
    await assertVisible(0)
    assert.equal(paginatedTranscriptReads, 0)
    await sessionRow('项目 B').locator('.thread-row').click()
    await page.getByText('项目 B 最近消息', { exact: true }).waitFor()
    assert.equal(await query.count(), 0)
    assert.equal(await first.count(), 0)
    assert.equal(commandWrites.length, 0)
  })
})

test('chat: same native thread ID is scoped to the selected environment', async () => {
  await loggedIn(async ({ page, sessionRow, reads, commandWrites }) => {
    await sessionRow('项目 A').locator('.thread-row').click()
    await page.getByText('项目 A 最近消息', { exact: true }).waitFor()
    await sessionRow('项目 B').locator('.thread-row').click()
    await page.getByText('项目 B 最近消息', { exact: true }).waitFor()
    assert.equal(await page.getByText('项目 A 最近消息', { exact: true }).count(), 0)
    assert.ok(reads.some((path) => path.includes('/targets/east/threads/shared/transcript')))
    assert.ok(reads.some((path) => path.includes('/targets/west/threads/shared/transcript')))
    assert.equal(commandWrites.length, 0)
  })
})

test('chat: header and list status follow the same scoped catalog despite stale control data', async () => {
  await loggedIn(
    async ({
      page,
      sessionRow,
      a,
      versions,
      publish,
      controls,
      updateAttention,
      commandWrites,
      showSessionList,
    }) => {
      controls.controlStatusOverride = { status: 'idle', needsAttention: false, pendingCount: 0 }
      const header = page.locator('.session-header-status')
      async function assertRowMetadata(title, text, device) {
        const metadata = sessionRow(title).locator('.thread-meta')
        await metadata.waitFor()
        assert.equal(await metadata.innerText(), `${text} · ${device}`)
        assert.equal(await metadata.getAttribute('title'), `${text} · ${device}`)
      }
      async function assertStatus(title, tone, dark, light) {
        const dot = sessionRow(title).locator('.session-avatar-status.' + tone)
        await dot.waitFor()
        await page.locator('.session-header-status.' + tone).waitFor()
        const text = { idle: '空闲', running: '正在执行', waiting: '等待交互', cold: '未加载' }[tone]
        const device = title === '项目 A' ? 'east' : 'west'
        await assertRowMetadata(title, text, device)
        if (tone === 'running') {
          assert.ok(!(await page.locator('.chat-sub').innerText()).includes(text))
          await page.locator('.chat-avatar .session-header-status.running').waitFor()
        } else await page.locator('.chat-sub').getByText(text, { exact: true }).waitFor()
        const colors = await header.evaluate((el, selector) => {
          const selectedDot = document.querySelector(selector)
          const root = document.documentElement
          const previous = root.dataset.theme
          try {
            return ['dark', 'light'].map((theme) => {
              root.dataset.theme = theme
              return [getComputedStyle(el).backgroundColor, getComputedStyle(selectedDot).backgroundColor]
            })
          } finally {
            if (previous === undefined) delete root.dataset.theme
            else root.dataset.theme = previous
          }
        }, '.thread-entry.selected .session-avatar-status')
        assert.deepEqual(colors, [
          [dark, dark],
          [light, light],
        ])
      }
      await sessionRow('项目 A').locator('.thread-row').click()
      await page.getByText('项目 A 最近消息', { exact: true }).waitFor()
      await assertStatus('项目 A', 'idle', 'rgb(86, 255, 173)', 'rgb(36, 135, 84)')
      a.status = 'active'
      versions.east.revision++
      publish()
      await assertStatus('项目 A', 'running', 'rgb(255, 211, 92)', 'rgb(202, 147, 0)')
      await sessionRow('项目 B').locator('.thread-row').click()
      await page.getByText('项目 B 最近消息', { exact: true }).waitFor()
      await assertStatus('项目 B', 'waiting', 'rgb(255, 96, 116)', 'rgb(211, 50, 62)')
      updateAttention(false)
      await assertStatus('项目 B', 'idle', 'rgb(86, 255, 173)', 'rgb(36, 135, 84)')
      await page.getByRole('button', { name: /加载更多会话/ }).click()
      await sessionRow('历史项目').locator('.thread-row').click()
      await assertStatus('历史项目', 'cold', 'rgb(145, 160, 170)', 'rgb(124, 135, 147)')
      await page.setViewportSize({ width: 390, height: 844 })
      await page.locator('.session-header-status.cold').waitFor()
      await showSessionList()
      await assertRowMetadata('历史项目', '未加载', 'west')
      assert.equal(commandWrites.length, 0)
    },
  )
})

test('preferences: pin applies only to the chosen target', async () => {
  await loggedIn(async ({ page, sessionRow, managePreference, preferences, lifecycleWrites, a }) => {
    const first = page.locator('.thread-entry').first()
    await first.getByText('项目 B', { exact: true }).waitFor()
    await managePreference('项目 A', 'east', '置顶会话')
    await first.getByText('项目 A', { exact: true }).waitFor()
    await first.getByTitle('已置顶').waitFor()
    assert.match(await first.locator('.thread-row').getAttribute('aria-description'), /已置顶/)
    assert.equal(await first.locator('.session-title-line').innerText(), '项目 A')
    assert.equal(await first.locator('.session-avatar-status').count(), 1)
    await sessionRow('项目 B').getByLabel('等待交互').waitFor()
    assert.deepEqual(preferences.east.data.pins, [a.id])
    assert.deepEqual(preferences.west.data.pins, [])
    await page.mouse.move(0, 0)
    const colors = await first.evaluate((pin) => {
      const other = document.querySelector('.thread-entry:not(.pinned):not(.selected)')
      const root = document.documentElement
      const previous = root.dataset.theme
      const pixel = document.createElement('canvas').getContext('2d')
      try {
        return ['dark', 'light'].map((theme) => {
          root.dataset.theme = theme
          const pinned = getComputedStyle(pin).backgroundColor
          pixel.fillStyle = pinned
          pixel.fillRect(0, 0, 1, 1)
          const [red, green, blue] = pixel.getImageData(0, 0, 1, 1).data
          return { theme, pinned, ordinary: getComputedStyle(other).backgroundColor, red, green, blue }
        })
      } finally {
        if (previous === undefined) delete root.dataset.theme
        else root.dataset.theme = previous
      }
    })
    for (const { theme, pinned, ordinary, red, green, blue } of colors) {
      assert.notEqual(pinned, ordinary)
      if (theme === 'dark') assert.ok(blue > green && green > red)
      else assert.ok(red > 210 && red === green && green === blue, `Expected light grey, got ${pinned}`)
    }
    const dividers = () =>
      page
        .locator('.thread-group')
        .evaluateAll((groups) =>
          groups
            .filter((g) => getComputedStyle(g).borderBottomWidth === '1px')
            .map((g) => g.classList.contains('pinned-section')),
        )
    assert.deepEqual(await dividers(), [true])
    await managePreference('项目 A', 'east', '取消置顶')
    await first.getByText('项目 B', { exact: true }).waitFor()
    assert.equal(await page.locator('.thread-entry.pinned').count(), 0)
    assert.deepEqual(await dividers(), [])
    assert.equal(lifecycleWrites.length, 0)
  })
})

test('preferences: mobile pin divider follows all pinned devices and disappears for one group', () =>
  withWorkspaceFixture(
    async (ctx) => {
      const { page, a, b, preferences } = ctx
      ctx.updateAttention(false, undefined, false)
      preferences.east.data.pins = [a.id]
      preferences.west.data.pins = [b.id]
      await loginWorkspace(ctx)
      await ctx.showSessionList()
      const button = (name) => page.getByRole('button', { name, exact: true })
      const lines = () =>
        page
          .locator('.thread-group')
          .evaluateAll((groups) => groups.map((group) => getComputedStyle(group).borderBottomWidth))
      await page.locator('.thread-entry.pinned').nth(1).waitFor()
      assert.equal(await page.locator('.pinned-section').count(), 1)
      assert.deepEqual(await lines(), ['1px', '0px'])
      await ctx.deviceFilter.selectOption('west')
      await ctx.sessionRow('项目 A').waitFor({ state: 'detached' })
      await ctx.sessionRow('项目 B').waitFor()
      assert.deepEqual(await lines(), ['0px'])
      await ctx.deviceFilter.selectOption('')
      await ctx.sessionRow('项目 A').waitFor()
      await button('批量管理').click()
      await page.locator('.batch-row-check').first().waitFor()
      assert.deepEqual(await lines(), ['1px', '0px'])
      await button('关闭批量管理').click()
      const search = page.getByRole('textbox', { name: '搜索会话', exact: true })
      for (const query of ['项目 A', '辅助项目']) {
        await search.fill(query)
        await search.press('Enter')
        await ctx.sessionRow(query).waitFor()
        await page.locator('.thread-group').nth(1).waitFor({ state: 'detached' })
        assert.deepEqual(await lines(), ['0px'])
      }
    },
    { hasTouch: true, viewport: { width: 390, height: 844 } },
  ))

// W07-077/098/099. An earlier catalog can reject a locator after the WSS
// version map has retired its epoch but before a chat has been selected.
for (const status of [403, 404, 503]) {
  test('a retired catalog cannot drop the verified history locator after ' + status, () =>
    withWorkspaceFixture(async (ctx) => {
      const { page, sessionRow, versions, commandWrites, lifecycleWrites } = ctx
      page.setDefaultTimeout(8000)
      ctx.updateAttention(false, undefined, false)
      await loginWorkspace(ctx)
      await page.getByRole('button', { name: /加载更多会话/ }).click()
      const opened = page.getByRole('heading', { name: '历史项目', exact: true })
      await sessionRow('历史项目').locator('.thread-row').click()
      await opened.waitFor()
      await page.waitForFunction(() => {
        const row = history.state?.codexRcOpenSession
        return row?.account && Number.isSafeInteger(row.revision)
      })
      const pending = Promise.withResolvers()
      const calls = []
      const lookup = (request) => new URL(request.url()).searchParams.get('search') === 'older-id'
      await page.route('**/api/v2/targets/**', async (route) => {
        const request = route.request()
        if (!lookup(request)) return route.fallback()
        calls.push([request.method(), new URL(request.url()).pathname])
        if (calls.length > 1) return route.fallback()
        await pending.promise
        return route.fulfill({ status, json: { detail: 'synthetic retired catalog' } })
      })
      try {
        await Promise.all([page.waitForRequest(lookup), page.reload()])
        await sessionRow('项目 B').waitFor()
        versions.west.epoch = 'west-recovered'
        versions.west.revision++
        ctx.publish()
        await sessionRow('项目 B').waitFor({ state: 'detached' })
        const retired = page.waitForResponse((r) => lookup(r.request()) && r.status() === status)
        pending.resolve()
        await retired
        await opened.waitFor()
        const current = await page.evaluate(() => {
          const row = history.state.codexRcOpenSession
          return [row.target, row.epoch, row.threadId]
        })
        assert.deepEqual(current, ['west', 'west-recovered', 'older-id'])
        // A 503 retries the old read once before the now-different epoch
        // rejects its answer. A new scoped GET must still precede selection.
        const expected = ['GET', '/api/v2/targets/west/threads']
        assert.deepEqual(calls, Array(status === 503 ? 3 : 2).fill(expected))
        assert.deepEqual([commandWrites, lifecycleWrites], [[], []])
      } finally {
        pending.resolve()
      }
    }),
  )
}
