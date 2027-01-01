import assert from 'node:assert/strict'
import test from 'node:test'
import { engine } from '../fixture-browser.mjs'
import { assertMobileMenuPosition } from '../session-inspection.mjs'
import { lastSessionTap, withWorkspaceFixture } from './fixture.mjs'
import { loginWorkspace } from './login.mjs'
import { swipe, touchDrag } from './touch.mjs'
import { loggedIn } from './logged-in.mjs'
import { presentQuestions } from './question-cards.mjs'

test('layout: pending approvals leave mobile filters, last session and composer usable', async () => {
  await loggedIn(
    async ({ page, sessionRow, statusFilter, deviceFilter, interactionWrites, commandWrites }) => {
      const stack = page.locator('.interaction-window-stack')
      assert.equal(await page.locator('.session-view-tabs').count(), 0)
      for (const width of [390, 320]) {
        await page.setViewportSize({ width, height: 844 })
        await stack.locator('.interaction-banner-title').getByText('项目 B · west', { exact: true }).waitFor()
        await page.waitForFunction(
          () => {
            const stack = document.querySelector('.interaction-window-stack')
            const accept = stack.querySelector('.interaction-banner-buttons .primary')
            if (!accept || stack.querySelector('.interaction-expanded')) return false
            const rect = accept.getBoundingClientRect()
            return (
              Math.abs(innerHeight - stack.getBoundingClientRect().bottom - 64) < 2 &&
              rect.bottom <= innerHeight - 64 &&
              accept.contains(document.elementFromPoint(rect.left + rect.width / 2, rect.bottom - 4))
            )
          },
          null,
          { timeout: 5000 },
        )
        await statusFilter.selectOption('loaded')
        assert.equal(await statusFilter.inputValue(), 'loaded')
        await deviceFilter.selectOption('')
        assert.equal(await page.getByLabel('筛选类型', { exact: true }).inputValue(), 'device')
      }
      await page.getByRole('button', { name: /加载更多会话/ }).click()
      await sessionRow('历史项目').waitFor()
      const cdp = engine === 'chromium' ? await page.context().newCDPSession(page) : null
      const inset = cdp ? 34 : 0
      await cdp?.send('Emulation.setSafeAreaInsetsOverride', { insets: { bottom: inset } })
      await page.setViewportSize({ width: 320, height: 490 })
      await lastSessionTap(page, inset, 18)
      await stack.getByRole('button', { name: '同意本次', exact: true }).click({ trial: true })
      await cdp?.detach()
      await page.setViewportSize({ width: 844, height: 390 })
      await sessionRow('项目 A').locator('.thread-row').click()
      const composer = page.getByRole('textbox', { name: '会话消息输入', exact: true })
      await composer.fill('横屏未发送草稿')
      await page.evaluate(() => {
        const viewport = window.visualViewport
        Object.defineProperties(viewport, {
          height: { value: 225, configurable: true },
          offsetTop: { value: 12, configurable: true },
        })
        viewport.dispatchEvent(new Event('resize'))
      })
      await page.waitForFunction(() => {
        const rect = document.querySelector('.workspace').getBoundingClientRect()
        return Math.abs(rect.height - 225) < 2 && Math.abs(rect.top - 12) < 2
      })
      assert.equal(await composer.inputValue(), '横屏未发送草稿')
      assert.ok(
        await composer.evaluate((node) => {
          const rect = node.getBoundingClientRect()
          return node === document.activeElement && rect.top >= 12 && rect.bottom <= 237
        }),
      )
      await page.evaluate(() => {
        Object.defineProperty(window.visualViewport, 'scale', { value: 1.3, configurable: true })
        window.visualViewport.dispatchEvent(new Event('resize'))
      })
      await page.waitForFunction(() => !document.documentElement.classList.contains('rc-mobile-viewport'))
      assert.equal(await composer.inputValue(), '横屏未发送草稿')
      assert.equal(interactionWrites.length, 0)
      assert.equal(commandWrites.length, 0)
    },
  )
})

test('layout: long approval details scroll independently of every decision button', async () => {
  await withWorkspaceFixture(
    async (ctx) => {
      const { page, b, controls, sessionRow, windowWrites } = ctx
      const approval = {
        key: 'same-request',
        method: 'item/fileChange/requestApproval',
        title: '文件修改审批',
        submitted: false,
        reason: '请核对修改范围。',
        fileChanges: 'src/fixture.ts\n'.repeat(75),
        diff: '+changed line\n'.repeat(900) + '+last line',
        options: ['accept', 'acceptForSession', 'decline', 'cancel'],
      }
      const pending = [approval, { ...approval, key: 'next' }, { ...approval, key: 'last' }]
      controls.windowFixtures = { west: pending, east: [] }
      b.pendingKeys = pending.map((item) => item.key)
      b.pendingCount = pending.length
      await loginWorkspace(ctx)
      await sessionRow('项目 B').locator('.thread-row').click()
      await page.locator('.composer textarea').waitFor()

      const details = page.locator('.request-approval-details[open]')
      async function verifyLayout(width, height) {
        await page.setViewportSize({ width, height })
        await page.evaluate(
          () => new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve))),
        )
        // Playwright's click() scrolls offscreen controls into view, so check
        // the hit targets directly before interacting with any of them.
        await page.waitForFunction(
          () => {
            const review = document.querySelector('.request-approval-details[open]')
            if (!review || review.clientHeight < 32 || review.scrollHeight <= review.clientHeight)
              return false
            const buttons = review.closest('.request-card').querySelectorAll('button.option')
            const stack = review.closest('.interaction-window-stack')
            const editor = document.querySelector('.composer textarea')
            if (stack && stack.getBoundingClientRect().bottom > editor.getBoundingClientRect().top)
              return false
            return (
              buttons.length === 4 &&
              [...buttons].every((button) => {
                const { left, width, top, bottom } = button.getBoundingClientRect()
                return [top + 2, bottom - 2].every((y) =>
                  button.contains(document.elementFromPoint(left + width / 2, y)),
                )
              })
            )
          },
          null,
          { timeout: 4000 },
        )
        const positions = await details.evaluate(async (review) => {
          const card = review.closest('.request-card')
          const actions = card.querySelector('.option-list')
          review.scrollTop = 0
          const before = actions.getBoundingClientRect().top
          review.scrollTop = review.scrollHeight
          await new Promise((resolve) => requestAnimationFrame(resolve))
          return {
            before,
            after: actions.getBoundingClientRect().top,
            scrolled: review.scrollTop > 0,
            endVisible:
              review.querySelector('[aria-label="Diff完整内容"]').getBoundingClientRect().bottom <=
              review.getBoundingClientRect().bottom + 1,
          }
        })
        assert.equal(positions.scrolled, true)
        assert.equal(positions.endVisible, true)
        assert.equal(positions.after, positions.before)
      }

      const sizes = [
        [1280, 800],
        [390, 720],
        [320, 568],
        [844, 390],
        [667, 320],
        [844, 300],
      ]
      const stack = page.locator('.interaction-window-stack')
      await page.setViewportSize({ width: 390, height: 844 })
      await page.waitForFunction(
        () => {
          const panel = document.querySelector('.interaction-window-stack')
          const input = document.querySelector('.composer textarea')
          return (
            panel.querySelector('.interaction-banner') &&
            input.getBoundingClientRect().top - panel.getBoundingClientRect().bottom >= 63
          )
        },
        null,
        { timeout: 5000 },
      )
      await stack.getByRole('button', { name: '查看详情', exact: true }).click()
      assert.equal(await details.getByLabel('Diff完整内容').textContent(), approval.diff)
      for (const [width, height] of sizes) await verifyLayout(width, height)
      await stack.getByRole('button', { name: '收起交互面板' }).click()
      await stack.locator('.interaction-stack-preview').first().waitFor()

      await page.setViewportSize({ width: 1280, height: 800 })
      await page.getByLabel('工作台工具', { exact: true }).getByRole('button', { name: '系统设置' }).click()
      const settings = page.getByRole('dialog', { name: '系统设置', exact: true })
      await settings.getByRole('tab', { name: '交互', exact: true }).click()
      await settings.getByLabel('待处理交互', { exact: true }).selectOption('false')
      await settings.getByRole('button', { name: '保存设置' }).click()
      await settings.getByRole('status').filter({ hasText: '已保存' }).waitFor()
      await settings.getByRole('button', { name: '关闭设置', exact: true }).click()
      const inline = page.getByRole('group', { name: '待处理交互', exact: true })
      const second = inline.locator('.request-card').nth(1)
      await second.locator('summary').click()
      for (const [width, height] of sizes) await verifyLayout(width, height)
      await verifyLayout(390, 720)
      await details.locator('summary').click()
      await inline.locator('.request-full-body').waitFor({ state: 'detached' })
      await second.locator('summary').click()
      await details.waitFor()
      await second.getByRole('button', { name: '折叠请求' }).click()
      await inline.locator('.request-full-body').waitFor({ state: 'detached' })
      await page.setViewportSize({ width: 844, height: 390 })
      await second.getByRole('button', { name: '展开请求' }).click()
      await second.getByText('查看详情', { exact: true }).waitFor()
      await page.setViewportSize({ width: 320, height: 720 })
      const close = (panel) => panel.getByRole('button', { name: '关闭待处理交互', exact: true })
      assert.equal(await close(second).innerText(), '关闭')
      assert.ok(
        await close(second).evaluate((button) => {
          const heading = button.closest('.request-heading')
          const rect = button.getBoundingClientRect()
          return Math.abs(heading.getBoundingClientRect().right - rect.right) < 1 && rect.right <= innerWidth
        }),
      )
      await close(second).click()
      assert.equal(await inline.locator('.request-card').count(), 2)
      await close(inline).first().click()
      await close(inline).click()
      await inline.waitFor({ state: 'detached' })
      await page.setViewportSize({ width: 1280, height: 800 })
      await sessionRow('项目 B').locator('.red-dot.big').waitFor()
      await page.getByRole('button', { name: '快捷处理 项目 B', exact: true }).click()
      await inline.locator('.request-card').nth(2).waitFor()
      assert.equal(windowWrites.length, 0)
    },
    { hasTouch: true },
  )
})

test('chat: the default left swipe falls back to the menu for an archived thread', () =>
  withWorkspaceFixture(
    async (ctx) => {
      const { page, created, row, statusFilter, sessionRow } = ctx
      ctx.updateAttention(false, undefined, false)
      created.push({
        target: 'west',
        archived: true,
        thread: { ...row('created-1', '归档项目'), attached: false, status: 'notLoaded' },
      })
      await loginWorkspace(ctx)
      await statusFilter.selectOption('archived')
      await sessionRow('归档项目').locator('.thread-row').click()
      const header = page.locator('.chat-header')
      await header.getByText('归档项目', { exact: true }).waitFor()
      assert.equal(await header.getByRole('button', { name: '工作计划' }).count(), 0)
      await swipe(header, 264, -160)
      const menu = page.getByRole('dialog', { name: '会话管理' })
      await menu.getByRole('heading', { name: '归档项目' }).waitFor()
      assert.equal(await menu.getByRole('button', { name: '工作计划' }).count(), 0)
      assert.deepEqual(ctx.lifecycleWrites, [])
    },
    { hasTouch: true, viewport: { width: 375, height: 667 } },
  ))

test('chat: mobile swipes with the menu preference open only the current menu or return to the list', async () => {
  await withWorkspaceFixture(
    async (ctx) => {
      const { page, sessionRow } = ctx
      page.setDefaultTimeout(5000)
      ctx.updateAttention(false, undefined, false)
      await loginWorkspace(ctx)
      await sessionRow('项目 A').locator('.thread-row').click()
      const input = page.getByLabel('会话消息输入', { exact: true })
      await input.fill('手势草稿')
      const transcript = page.locator('.chat .transcript')
      const menu = page.getByRole('dialog', { name: '会话管理' })
      const list = page.getByRole('complementary', { name: '会话列表' })
      await page.locator('.chat-avatar .session-header-status').waitFor()
      for (const name of ['SSH 终端', '当前会话更多操作'])
        await page.locator('.chat-header').getByLabel(name).waitFor()
      await swipe(input, 230, -150)
      await swipe(transcript, 275, -18)
      await swipe(transcript, 275, -110, 145)
      await swipe(transcript, 371, -140)
      await swipe(transcript, 275, -140, 0, 'touchcancel')
      const settled = () => page.locator('.workspace[data-swipe]').waitFor({ state: 'detached' })
      await settled()
      for (const dx of [-180, 180]) {
        await swipe(transcript, 180, dx, 0, 'hold')
        const pane = page.locator(dx < 0 ? '.session-menu-dialog' : '.chat')
        await pane.waitFor()
        const rect = await pane.boundingBox()
        const expectedX = dx < 0 ? page.viewportSize().width - 90 : 90
        assert.ok(Math.abs(rect.x - expectedX) < 2, JSON.stringify(rect))
        if (dx < 0) assert.equal(await menu.count(), 0)
        else assert.ok(await page.locator('.sessions').isVisible())
        await transcript.dispatchEvent('touchcancel')
        await settled()
      }
      assert.equal(await menu.count(), 0)
      assert.equal(await input.inputValue(), '手势草稿')
      const drag = await touchDrag(page)
      await drag(transcript, 275, -170, 9)
      await menu.waitFor()
      await settled()
      await menu.getByText('项目 A', { exact: true }).waitFor()
      await assertMobileMenuPosition(menu)
      assert.ok(
        await menu
          .locator('button.menu-action')
          .evaluateAll((nodes) =>
            nodes.every(
              (n) =>
                n.querySelector('svg') &&
                n.offsetHeight >= 44 &&
                getComputedStyle(n).borderTopStyle !== 'none',
            ),
          ),
      )
      for (const name of ['查看操作记录', '归档', '快捷动作'])
        assert.equal(await menu.getByRole('button', { name, exact: true }).count(), 0)
      if (process.env.MENU_SHOT) await page.screenshot({ path: process.env.MENU_SHOT })
      await swipe(menu, 90, 160, 0, 'hold')
      assert.ok(Math.abs((await menu.boundingBox()).x - 80) < 2)
      await menu.dispatchEvent('touchcancel')
      await settled()
      await swipe(menu, 90, 24)
      await settled()
      await swipe(menu, 90, 15, 130)
      await assertMobileMenuPosition(menu)
      await drag(menu, 90, 170)
      await menu.waitFor({ state: 'detached' })
      assert.equal(await input.inputValue(), '手势草稿')
      assert.ok(await transcript.isVisible())
      await drag(transcript, 70, 165)
      await settled()
      await list.waitFor()
      const rows = page.locator('.thread-list')
      if (process.env.MENU_SHOT) await page.screenshot({ path: process.env.MENU_SHOT + '.list.png' })
      // Touch-only layouts retain the pull gesture and the original compact header.
      assert.equal(
        await page.locator('.list-header .scan-button,.list-header .list-search-toggle').count(),
        0,
      )
      const search = page.getByPlaceholder('搜索', { exact: true })
      await search.fill('项目 A')
      await search.press('Enter')
      await sessionRow('项目 B').waitFor({ state: 'hidden' })
      await search.press('Escape')
      await sessionRow('项目 B').waitFor()
      const drawer = page.getByRole('dialog', { name: '导航侧栏' })
      await swipe(rows, 90, 30)
      await swipe(rows, 90, 160, 0, 'touchcancel')
      await swipe(rows, 90, 80, -130)
      assert.equal(await drawer.count(), 0)
      const entry = sessionRow('项目 A')
      await drag(entry.locator('.thread-row'), 230, -150, 4)
      const mute = entry.getByRole('button', { name: '勿扰', exact: true })
      await mute.waitFor()
      await page.setViewportSize({ width: 320, height: 667 })
      assert.ok(
        await entry.evaluate((el) => {
          const row = el.getBoundingClientRect()
          const buttons = [...el.querySelectorAll('.row-quick-actions button')]
          return (
            buttons.length === 4 &&
            buttons.every((b) => {
              const r = b.getBoundingClientRect()
              const range = document.createRange()
              range.selectNodeContents(b)
              const text = range.getBoundingClientRect()
              return (
                b.childElementCount === 0 &&
                Math.abs(text.top + text.height / 2 - r.top - r.height / 2) < 2 &&
                r.left >= row.left &&
                r.right <= row.right &&
                b.scrollWidth <= b.clientWidth
              )
            })
          )
        }),
      )
      await mute.click()
      await page.setViewportSize({ width: 375, height: 667 })
      await entry.getByLabel('已勿扰').waitFor()
      assert.equal(await entry.locator('.row-quick-actions').count(), 0)
      await drag(sessionRow('项目 A').locator('.thread-row'), 66, 164, 6)
      await drawer.waitFor()
      await settled()
      await swipe(drawer, 190, -20)
      await settled()
      await swipe(drawer, 190, -80, 150)
      await swipe(drawer, 190, -150, 0, 'hold')
      assert.ok((await drawer.boundingBox()).x < -50)
      await drawer.dispatchEvent('touchcancel')
      await settled()
      assert.ok(Math.abs((await drawer.boundingBox()).x) < 1)
      await drag(drawer, 190, -150)
      await drawer.waitFor({ state: 'hidden' })
      await drag(rows, 65, 160)
      await drawer.waitFor()
      await page.locator('.rail-scrim').click({ position: { x: 345, y: 220 } })
      await drawer.waitFor({ state: 'hidden' })
      await list.waitFor()
      await swipe(rows, 180, 1, 32)
      await swipe(rows, 180, 1, 210, 'touchcancel')
      assert.equal(ctx.scanWrites.length, 0)
      await drag(rows, 180, 1, 205)
      const notice = page.locator('.list-heading').getByText('扫描完成', { exact: true })
      await notice.waitFor()
      const started = Date.now()
      await notice.waitFor({ state: 'detached', timeout: 4100 })
      assert.ok(Date.now() - started >= 2700)
      assert.equal(ctx.scanWrites.length, 2)
      await sessionRow('项目 A').locator('.thread-row').click()
      // A returning draft stays hidden until the current session has been verified.
      await input.and(page.locator(':enabled')).waitFor()
      assert.equal(await input.inputValue(), '手势草稿')
      assert.equal(ctx.commandWrites.length, 0)
      assert.equal(ctx.interactionWrites.length, 0)
      assert.equal(ctx.lifecycleWrites.length, 0)
    },
    {
      terminal: true,
      hasTouch: true,
      viewport: { width: 375, height: 667 },
      personal: { revision: 1, settings: { chatSwipeLeft: 'menu' } },
    },
  )
})

test('W18-584: a changing status bar moves the approval anchor without a window resize', async () => {
  await loggedIn(async ({ page, sessionRow, interactionWrites, commandWrites }) => {
    await sessionRow('项目 A').locator('.thread-row').click()
    const status = page.locator('.chat .session-status-bar')
    await status.waitFor()
    await page.getByRole('region', { name: '待处理交互', exact: true }).waitFor()
    const editor = page.locator('.chat .composer-input')
    const box = () => editor.boundingBox()
    const aligned = () =>
      page.waitForFunction(
        () => {
          const top = document.querySelector('.chat .composer-input').getBoundingClientRect().top
          const bottom = document.querySelector('.interaction-window-stack').getBoundingClientRect().bottom
          return Math.abs(top - bottom - 8) < 2
        },
        undefined,
        { timeout: 4000 },
      )
    // Establish a settled starting layout, then change only the sibling height.
    await page.evaluate(() => window.dispatchEvent(new Event('resize')))
    await aligned()
    const before = await box()
    await status.evaluate((node) => (node.style.marginTop = '53px'))
    await aligned()
    const raised = await box()
    assert.equal(raised.height, before.height)
    assert.ok(Math.abs(before.y - raised.y - 53) < 1)
    await status.evaluate((node) => node.style.removeProperty('margin-top'))
    await aligned()
    assert.equal((await box()).y, before.y)
    // A wrapped status row can expand and collapse between two observer
    // deliveries. Arrange for the dock to measure exactly that interim box.
    const shifted = await page.evaluate(async () => {
      const frame = () => new Promise((resolve) => requestAnimationFrame(resolve))
      await frame()
      await frame()
      await frame()
      const status = document.querySelector('.chat .session-status-bar')
      const editor = document.querySelector('.chat .composer-input')
      const measure = editor.getBoundingClientRect.bind(editor)
      const original = measure().top
      let intermediate = false
      editor.getBoundingClientRect = () => {
        const rect = measure()
        if (Math.abs(original - rect.top - 53) < 1) intermediate = true
        return rect
      }
      requestAnimationFrame(() => {
        status.style.marginTop = '53px'
      })
      document.dispatchEvent(new Event('focusin'))
      requestAnimationFrame(() => {
        status.style.marginTop = ''
      })
      await frame()
      delete editor.getBoundingClientRect
      await frame()
      return intermediate
    })
    assert.ok(shifted)
    await aligned()
    assert.deepEqual(interactionWrites, [])
    assert.deepEqual(commandWrites, [])
  })
})

test('W18-068: a short desktop with a visible rail keeps approval decisions clear of the editor', () =>
  withWorkspaceFixture(async (ctx) => {
    const { page, controls, a, sessionRow, windowWrites, commandWrites } = ctx
    ctx.updateAttention(false, undefined, false)
    const request = {
      key: 'short-desktop',
      title: '文件修改审批',
      method: 'item/fileChange/requestApproval',
      fileChanges: 'fixture.txt\n'.repeat(75),
      diff: '+ line\n'.repeat(900),
      options: ['accept', 'acceptForSession', 'decline', 'cancel'],
      submitted: false,
    }
    controls.windowFixtures = { east: [request], west: [] }
    Object.assign(a, {
      pendingKeys: [request.key],
      pendingCount: 1,
      needsAttention: true,
      blockingAttention: true,
    })
    await loginWorkspace(ctx)
    await sessionRow('项目 A').locator('.thread-row').click()
    await page.locator('.composer textarea').waitFor()
    const stack = page.locator('.interaction-window-stack')
    await stack.getByRole('button', { name: '查看详情', exact: true }).click()
    await stack.getByLabel('Diff完整内容').waitFor()
    for (const width of [761, 844, 969, 1024]) {
      await page.setViewportSize({ width, height: 300 })
      await page.waitForFunction(
        () => {
          const stack = document.querySelector('.interaction-window-stack')
          const editor = document.querySelector('.composer textarea')
          return stack.getBoundingClientRect().bottom <= editor.getBoundingClientRect().top
        },
        null,
        { timeout: 4000 },
      )
      const visible = await stack.evaluate(async (host) => {
        await new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve)))
        const review = host.querySelector('.request-approval-details[open]')
        const editor = document.querySelector('.composer textarea')
        const buttons = Array.from(host.querySelectorAll('.request-card button.option'))
        review.scrollTop = review.scrollHeight
        return [
          host.getBoundingClientRect().bottom <= editor.getBoundingClientRect().top,
          review.clientHeight >= 32 && review.scrollTop > 0,
          buttons.length,
          buttons.every((button) => {
            const rect = button.getBoundingClientRect()
            return [rect.top + 2, rect.bottom - 2].every((y) =>
              button.contains(document.elementFromPoint(rect.left + rect.width / 2, y)),
            )
          }),
        ]
      })
      assert.deepEqual(visible, [true, true, 4, true], String(width))
    }
    assert.deepEqual([windowWrites, commandWrites], [[], []])
  }))

test('W18-587/590/594/596/603-605: mobile dock lift, list clearance and keyboard anchor', () =>
  withWorkspaceFixture(
    async (ctx) => {
      const { page, interactionWrites, windowWrites, commandWrites } = ctx
      ctx.updateAttention(false, undefined, false)
      await loginWorkspace(ctx)
      const stack = page.locator('.interaction-window-stack')
      const verify = (lift, keyboard = false, answering = false) =>
        page.waitForFunction(
          ({ lift, keyboard, answering }) => {
            const list = document.querySelector('.workspace.mobile-layout:not(.mobile-chat) .thread-list')
            if (!list || document.documentElement.classList.contains('rc-keyboard-open') !== keyboard)
              return false
            const dock = document.querySelector('.interaction-window-stack')
            const height = list.style.getPropertyValue('--list-dock-height')
            const style = getComputedStyle(list)
            const close = (a, b) => Math.abs(a - b) < 1
            const pixels = dock ? Math.ceil(dock.getBoundingClientRect().height) : 0
            const extra = pixels + (lift ?? 0)
            if (
              !close(parseFloat(style.paddingBottom), 16 + extra) ||
              !close(parseFloat(style.scrollPaddingBottom), 8 + extra)
            )
              return false
            if (lift === null) return !dock && height === ''
            if (!dock || !pixels || height !== pixels + 'px') return false
            const rect = dock.getBoundingClientRect()
            return (
              dock.classList.contains('interaction-answer-in-workspace') === answering &&
              (!answering || close(dock.parentElement.getBoundingClientRect().bottom - rect.bottom, 8)) &&
              close(window.visualViewport.height - rect.bottom, 8 + lift) &&
              close(
                parseFloat(getComputedStyle(dock).maxHeight),
                parseFloat(dock.style.getPropertyValue('--interaction-max-height')) - lift,
              )
            )
          },
          { lift, keyboard, answering },
          { timeout: 5000 },
        )
      const keyboard = (open) =>
        page.evaluate((open) => {
          const viewport = window.visualViewport
          if (open) Object.defineProperty(viewport, 'height', { value: 560, configurable: true })
          else delete viewport.height
          viewport.dispatchEvent(new Event('resize'))
        }, open)
      await verify(null)
      ctx.updateAttention(true, 'lift-approval')
      await stack.locator('.interaction-banner-buttons .primary:enabled').waitFor()
      await verify(56)
      for (const [width, height, lift] of [
        [390, 560, 32],
        [667, 320, 0],
        [390, 400, 0],
        [390, 844, 56],
      ]) {
        await page.setViewportSize({ width, height })
        await verify(lift)
      }
      // The same dock remains mounted. A 560px keyboard viewport must not
      // get the 32px lift that applied to a normal 560px window above.
      await keyboard(true)
      await verify(0, true)
      await keyboard(false)
      await verify(56)
      await stack.getByRole('button', { name: '关闭待处理交互', exact: true }).tap()
      await verify(null)

      // Opening a text answer uses the workspace edge even before a keyboard appears.
      ctx.updateAttention(false, undefined, false)
      presentQuestions(
        ctx,
        [{ id: 'scope', header: '范围', question: '核对范围', isOther: true, options: [] }],
        true,
      )
      const enter = stack.getByRole('button', { name: '输入', exact: true })
      await enter.waitFor()
      await verify(56)
      await enter.tap()
      const answer = stack.getByPlaceholder('输入其他操作或答案')
      await answer.fill('作答草稿')
      await verify(0, false, true)
      await keyboard(true)
      await verify(0, true, true)
      await keyboard(false)
      await verify(0, false, true)
      assert.equal(await answer.inputValue(), '作答草稿')
      assert.deepEqual([interactionWrites, windowWrites, commandWrites], [[], [], []])
    },
    { hasTouch: true, viewport: { width: 390, height: 844 } },
  ))
