// FE11 R20. Keep the first usable title coordinates, including the interval before the first frame.
import assert from 'node:assert/strict'
import test from 'node:test'
import { engine } from '../../frontend/tests/fixture-browser.mjs'
import { withWorkspaceFixture } from '../../frontend/tests/workspace/fixture.mjs'
import { loginWorkspace } from '../../frontend/tests/workspace/login.mjs'

async function observeMount(page) {
  await page.evaluate(() => {
    const observer = new MutationObserver(() => {
      const title = document.querySelector('.interaction-banner-title')
      if (!title) return
      observer.disconnect()
      const toggle = title.closest('.interaction-banner-summary').querySelector('button')
      const original = document.activeElement
      function measure() {
        const rect = title.getBoundingClientRect()
        const x = rect.left + 5
        const y = rect.top + rect.height / 2
        return {
          x,
          y,
          titleHit: x < toggle.getBoundingClientRect().left && document.elementFromPoint(x, y) === toggle,
          sameFocus: document.activeElement === original,
        }
      }
      const first = measure()
      requestAnimationFrame(() => {
        const frame = measure()
        requestAnimationFrame(() => {
          window.dockPositions = [first, frame, measure()]
        })
      })
    })
    observer.observe(document.body, { subtree: true, childList: true })
  })
}

function twoApprovals(ctx) {
  const requests = ['first', 'second'].map((key) => ({
    key,
    title: '合成审批 ' + key,
    method: 'item/commandExecution/requestApproval',
    command: 'echo fixture',
    options: ['accept', 'decline'],
    submitted: false,
    contextIncomplete: false,
  }))
  ctx.controls.windowFixtures = { east: [], west: requests }
  ctx.updateAttention(true, requests[0].key, false)
  ctx.b.pendingKeys = requests.map((r) => r.key)
  ctx.b.pendingCount = requests.length
  ctx.publish()
}

for (const touch of [false, true]) {
  const profile = touch ? { hasTouch: true, viewport: { width: 390, height: 820 } } : {}
  const id = touch ? 'W18-943' : 'W18-942'
  for (const multiple of [false, true]) {
    test([id, 'W18-276/286', engine, multiple ? 'stack with draft' : 'single approval'].join(' · '), () =>
      withWorkspaceFixture(async (ctx) => {
        const { page, sessionRow, interactionWrites, windowWrites, commandWrites } = ctx
        page.setDefaultTimeout(5000)
        ctx.updateAttention(false, undefined, false)
        await loginWorkspace(ctx)
        const draft = page.getByRole('textbox', { name: '会话消息输入', exact: true })
        if (multiple) {
          const row = sessionRow('项目 A').locator('.thread-row')
          if (touch) await row.tap()
          else await row.click()
          await draft.fill('保留草稿')
        }
        await observeMount(page)
        if (multiple) twoApprovals(ctx)
        else ctx.updateAttention(true, 'synthetic-approval')
        await page.waitForFunction(() => !!window.dockPositions)
        const [first, frame, settled] = await page.evaluate(() => window.dockPositions)
        assert.ok(first.titleHit)
        assert.deepEqual(frame, first)
        assert.deepEqual(settled, first)
        const focused = multiple ? draft : page.locator('.interaction-banner-buttons .primary:enabled')
        assert.ok(await focused.evaluate((el) => document.activeElement === el))
        assert.equal(await page.locator('.interaction-stack-preview').count(), Number(multiple))
        const { x, y } = first
        if (touch) await page.touchscreen.tap(x, y)
        else if (multiple) {
          await page.mouse.move(x, y)
          await page.mouse.down()
          await page.setViewportSize({ width: 1180, height: 800 })
          await page.evaluate(
            () => new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(done))),
          )
          assert.ok(
            await page.evaluate(
              ([x, y]) => document.elementFromPoint(x, y)?.matches('.interaction-banner-main'),
              [x, y],
            ),
          )
          await page.mouse.up()
        } else await page.mouse.click(x, y)
        const card = page.locator('.interaction-dock .request-card.request-approval')
        await card.waitFor()
        assert.equal(await card.count(), 1)
        const collapse = page.getByRole('button', { name: '收起交互面板', exact: true })
        assert.equal(await collapse.getAttribute('aria-expanded'), 'true')
        assert.ok(
          await card.locator('button.option.chosen:enabled').evaluate((el) => document.activeElement === el),
        )
        if (multiple) {
          assert.match(
            await page.locator('.interaction-dock .dialog-header h2').innerText(),
            /合成审批 first/,
          )
          assert.equal(await draft.inputValue(), '保留草稿')
        }
        assert.deepEqual([interactionWrites, windowWrites, commandWrites], [[], [], []])
      }, profile),
    )
  }
}

// Observe the native lifecycle in the isolated browser without holding DOM nodes or changing delivery.
test('W18-584 · opening and closing a dock twice releases its layout observers · ' + engine, () =>
  withWorkspaceFixture(async (ctx) => {
    const { page, sessionRow, interactionWrites, windowWrites, commandWrites } = ctx
    page.setDefaultTimeout(5000)
    ctx.updateAttention(false, undefined, false)
    await page.addInitScript(() => {
      const tracked = new Set()
      const roles = [
        '.workspace',
        '.interaction-window-stack',
        '.composer-input',
        '.composer',
        '.chat',
        '.transcript-wrap',
      ]
      window.ResizeObserver = class extends ResizeObserver {
        ids = new WeakMap()
        active = new Map()
        observe(target, ...options) {
          super.observe(target, ...options)
          const role = roles.find((selector) => target.matches(selector))
          if (!this.ids.has(target)) this.ids.set(target, Symbol())
          this.active.set(this.ids.get(target), role ?? target.tagName)
          if (role === '.workspace' || role === '.interaction-window-stack') tracked.add(this.active)
        }
        unobserve(target) {
          super.unobserve(target)
          this.active.delete(this.ids.get(target))
        }
        disconnect() {
          super.disconnect()
          this.active.clear()
        }
      }
      window.dockWatches = () => [...tracked].flatMap((map) => [...map.values()]).sort()
    })
    const observations = () => page.evaluate(() => window.dockWatches())
    await loginWorkspace(ctx)
    await sessionRow('项目 A').locator('.thread-row').click()
    await page.locator('.chat .composer-input').waitFor()
    const status = page.locator('.chat .session-status-bar')
    await status.waitFor()
    const stack = page.locator('.interaction-window-stack')
    assert.deepEqual(await observations(), [])
    for (const key of ['first', 'second']) {
      ctx.updateAttention(true, key)
      await stack.locator('.interaction-banner-buttons .primary:enabled').waitFor()
      const active = await observations()
      for (const name of [
        '.workspace',
        '.interaction-window-stack',
        '.composer-input',
        '.composer',
        '.chat',
        '.transcript-wrap',
      ])
        assert.equal(active.filter((entry) => entry === name).length, 1, name)
      const { y } = await stack.boundingBox()
      for (const shift of [45, 0]) {
        await status.evaluate((el, delta) => (el.style.marginTop = delta ? delta + 'px' : ''), shift)
        await page.waitForFunction(
          (top) =>
            Math.abs(document.querySelector('.interaction-window-stack').getBoundingClientRect().top - top) <
            2,
          y - shift,
        )
      }
      await stack.getByRole('button', { name: '关闭待处理交互', exact: true }).click()
      await stack.waitFor({ state: 'detached' })
      assert.deepEqual(await observations(), [])
      assert.equal(
        await page
          .locator('.thread-list')
          .evaluate((list) => list.style.getPropertyValue('--list-dock-height')),
        '',
      )
      await sessionRow('项目 B').locator('.red-dot.big').waitFor()
    }
    assert.deepEqual([interactionWrites, windowWrites, commandWrites], [[], [], []])
  }),
)
