import assert from 'node:assert/strict'
import test from 'node:test'
import { withWorkspaceFixture } from './fixture.mjs'
import { loginWorkspace } from './login.mjs'

function withScreen(mobile, run) {
  return withWorkspaceFixture(
    async (ctx) => {
      const { page } = ctx
      let bytes = 0,
        saves = 0
      await page.routeWebSocket('**/api/v2/terminal', (ws) => {
        ws.onMessage((data) => {
          if (typeof data !== 'string') {
            bytes += data.length
            return
          }
          if (JSON.parse(data).type !== 'open') return
          ws.send(
            JSON.stringify({ type: 'ready', user: 'fixture', host: 'fixture.invalid', port: 22, slot: 1 }),
          )
          ws.send(Buffer.from('fixture sample'))
        })
      })
      ctx.updateAttention(false, undefined, false)
      await loginWorkspace(ctx)
      await ctx.sessionRow('项目 A').locator('.thread-row').click()
      await page.getByRole('button', { name: 'SSH 终端', exact: true }).click()
      const pane = page.getByRole('region', { name: 'SSH 终端' })
      const row = pane.locator('.xterm-rows > div').filter({ hasText: 'fixture sample' }).first()
      await row.waitFor()
      page.on('request', (r) => {
        if (r.method() === 'PUT' && r.url().endsWith('/api/v2/appearance')) saves++
      })
      await page.evaluate(() => {
        window.checks = []
        Object.defineProperty(navigator, 'clipboard', {
          configurable: true,
          value: {
            writeText: async (text) => {
              window.checks.push([text.trim() === 'fixture sample', text === 'sample'])
            },
          },
        })
      })
      await run({ page, pane, row })
      assert.deepEqual([bytes, saves], [0, 0])
      assert.deepEqual(ctx.commandWrites, [])
    },
    {
      terminal: true,
      hasTouch: true,
      viewport: mobile ? { width: 375, height: 812 } : { width: 1250, height: 800 },
    },
  )
}

test('W23-227,228: right click exposes the selected range, only the explicit shortcut copies', () =>
  withScreen(false, async ({ page, pane, row }) => {
    const box = await row.boundingBox()
    assert.ok(box)
    const y = box.y + box.height / 2
    await page.mouse.move(box.x + 1, y)
    await page.mouse.down()
    await page.mouse.move(box.x + box.width / 2, y, { steps: 6 })
    await page.mouse.up()
    await page.evaluate(() =>
      window.addEventListener(
        'contextmenu',
        (event) => {
          window.menuAllowed = !event.defaultPrevented
        },
        { once: true },
      ),
    )
    await page.mouse.click(box.x + 10, y, { button: 'right' })
    assert.equal(await page.evaluate(() => window.menuAllowed), true)
    assert.deepEqual(await page.evaluate(() => window.checks), [])
    const input = pane.locator('.xterm-helper-textarea')
    assert.equal(
      await input.evaluate(
        (el) => el.value.slice(el.selectionStart, el.selectionEnd).trim() === 'fixture sample',
      ),
      true,
    )
    await page.keyboard.press('Control+Shift+C')
    assert.deepEqual(await page.evaluate(() => window.checks), [[true, false]])
    assert.equal(await pane.locator('.copy-output').count(), 0)
  }))

test('W23-229,230,232,235: output snapshot copies only the chosen interval', () =>
  withScreen(false, async ({ page, pane }) => {
    const field = pane.locator('.xterm-helper-textarea')
    await field.focus()
    await page.keyboard.press('Control+Shift+C')
    const area = pane.getByLabel('终端输出', { exact: true })
    assert.equal(await area.evaluate((el) => el.readOnly), true)
    await area.evaluate((el) => {
      el.focus()
      const start = el.value.indexOf('sample')
      el.setSelectionRange(start, start + 6)
    })
    await pane.getByRole('button', { name: '复制选中' }).click()
    assert.deepEqual(await page.evaluate(() => window.checks), [[false, true]])
    assert.equal(await pane.getByText('已复制', { exact: true }).isVisible(), true)
    await pane.getByRole('button', { name: '返回终端' }).click()
    await area.waitFor({ state: 'detached' })
    assert.equal(await field.evaluate((el) => document.activeElement === el), true)
  }))

test('W23-237: holding a selectable row gives the browser first chance, then expands a word', () =>
  withScreen(true, async ({ page, row }) => {
    const initial = await row.evaluate((el) => {
      const box = el.getBoundingClientRect()
      const x = box.left + box.height * 1.5,
        y = box.top + box.height / 2
      const target = document.elementFromPoint(x, y)
      const touch = new Event('touchstart', { bubbles: true })
      Object.defineProperty(touch, 'touches', { value: [{ clientX: x, clientY: y }] })
      getSelection().removeAllRanges()
      target.dispatchEvent(touch)
      return [el.contains(target), getComputedStyle(target).userSelect, getSelection().isCollapsed]
    })
    assert.deepEqual(initial, [true, 'text', true])
    await page.waitForTimeout(800)
    assert.equal(await page.evaluate(() => getSelection().toString().trim() === 'fixture'), true)
    await row.dispatchEvent('touchend')
    assert.deepEqual(await page.evaluate(() => window.checks), [])
  }))

test('W23-224–226: cancel by button, backdrop or Escape restores focus and never saves consent', () =>
  withScreen(false, async ({ page, pane }) => {
    const input = pane.locator('.xterm-helper-textarea')
    await input.focus()
    for (const way of ['button', 'backdrop', 'Escape']) {
      await input.evaluate((el) => {
        const event = new Event('paste', { bubbles: true, cancelable: true })
        Object.defineProperty(event, 'clipboardData', { value: { getData: () => 'fixture\n' } })
        el.dispatchEvent(event)
      })
      const dialog = pane.getByRole('dialog', { name: '确认粘贴' })
      await dialog.waitFor()
      const checkbox = dialog.getByRole('checkbox')
      assert.equal(await checkbox.isChecked(), false)
      await checkbox.check()
      if (way === 'button') await dialog.getByRole('button', { name: '取消' }).click()
      if (way === 'backdrop') await pane.locator('.paste-backdrop').click({ position: { x: 6, y: 6 } })
      if (way === 'Escape') await page.keyboard.press('Escape')
      await dialog.waitFor({ state: 'detached' })
      assert.equal(await input.evaluate((el) => document.activeElement === el), true)
    }
    assert.deepEqual(await page.evaluate(() => window.checks), [])
  }))
