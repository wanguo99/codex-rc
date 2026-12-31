import assert from 'node:assert/strict'
import { readFile } from 'node:fs/promises'
import { resolve } from 'node:path'
import test from 'node:test'
import axe from 'axe-core'
import { engine } from '../fixture-browser.mjs'
import { withWorkspaceFixture } from '../workspace/fixture.mjs'
import { loginWorkspace } from '../workspace/login.mjs'

// Keep every historical breakpoint, including both sides of 760 and short landscape.
const desktop = [
  [1280, 800],
  [1360, 840],
  [1920, 1080],
  [761, 840],
  [760, 840],
]
const touch = [
  [390, 844],
  [320, 568],
  [320, 680],
  [375, 812],
  [430, 932],
  [844, 390],
  [844, 300],
  [768, 1024],
  [1024, 768],
]
const frames = (page) =>
  page.evaluate(() => new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r))))
const draft = '多行草稿与很长的单词\n'.repeat(18) + 'unbroken'.repeat(50)
const button = (scope, name) => scope.getByRole('button', { name, exact: true })
const inventory = new URL('../../../docs/product-inventory/contracts/web.jsonl', import.meta.url)
const routes = (await readFile(inventory, 'utf8'))
  .trim()
  .split('\n')
  .map(JSON.parse)
  .filter(({ id }) => id.startsWith('H'))
  .flatMap(({ transport }) =>
    transport.map((path) => new RegExp('^' + path.replace(/\{[^}]+\}/g, '[^/]+') + '$')),
  )

async function open(ctx, hasTouch) {
  const { page, origin } = ctx
  page.setDefaultTimeout(8000)
  const errors = []
  page.on('pageerror', (e) => errors.push(/ResizeObserver/.test(e.message) ? 'resize' : e.name))
  page.on('request', (request) => {
    const url = new URL(request.url())
    if (
      url.origin === origin &&
      url.pathname.startsWith('/api/v2/') &&
      !routes.some((rule) => rule.test(request.method() + ' ' + url.pathname))
    )
      errors.push('unmapped')
  })
  await loginWorkspace(ctx)
  await ctx.sessionRow('项目 A').locator('.thread-row')[hasTouch ? 'tap' : 'click']()
  await page.getByText('项目 A 最近消息', { exact: true }).waitFor()
  const input = page.getByRole('textbox', { name: '会话消息输入', exact: true })
  const dock = page.getByRole('region', { name: '待处理交互', exact: true })
  await dock.waitFor()
  await input.fill(draft)
  await page.waitForFunction(() => {
    const area = document.querySelector('.composer-editor textarea')
    return area.scrollHeight > area.clientHeight
  })
  await page.evaluate(() => document.fonts.ready)
  return {
    input,
    dock,
    verify() {
      const writes = [ctx.windowWrites.length, ctx.commandWrites.length, ctx.interactionWrites.length]
      console.log(JSON.stringify({ engine, hasTouch, writes, errors }))
      assert.deepEqual(writes, [0, 0, 0])
      assert.deepEqual(errors, [])
    },
  }
}

// WCAG relative luminance on actual computed foregrounds and flat backgrounds.
// Leave translucent layers over imagery to axe and human inspection.
function sample(el) {
  const box = el.getBoundingClientRect()
  const { height, offsetTop, width, offsetLeft } = visualViewport
  const visible =
    box.left >= offsetLeft - 1 &&
    box.top >= offsetTop - 1 &&
    box.right <= offsetLeft + width + 1 &&
    box.bottom <= offsetTop + height + 1
  const hit = el.contains(document.elementFromPoint(box.x + box.width / 2, box.y + box.height / 2))
  const canvas = document.createElement('canvas')
  canvas.width = canvas.height = 1
  const pixel = canvas.getContext('2d', { willReadFrequently: true })
  function color() {
    return [...pixel.getImageData(0, 0, 1, 1).data]
  }
  function luminance([red, green, blue]) {
    const linear = (x) => (x / 255 <= 0.04045 ? x / 255 / 12.92 : ((x / 255 + 0.055) / 1.055) ** 2.4)
    return 0.2126 * linear(red) + 0.7152 * linear(green) + 0.0722 * linear(blue)
  }
  let ratio = null
  pixel.globalCompositeOperation = 'destination-over'
  for (let parent = el; parent; parent = parent.parentElement) {
    const style = getComputedStyle(parent)
    if (style.opacity !== '1' || style.backgroundImage !== 'none') break
    pixel.fillStyle = style.backgroundColor
    pixel.fillRect(0, 0, 1, 1)
    const background = color()
    if (background[3] !== 255) continue
    pixel.globalCompositeOperation = 'source-over'
    pixel.fillStyle = getComputedStyle(el).color
    pixel.fillRect(0, 0, 1, 1)
    const a = luminance(background),
      b = luminance(color())
    ratio = (Math.max(a, b) + 0.05) / (Math.min(a, b) + 0.05)
    break
  }
  return { visible, hit, ratio, box: [box.x, box.y, box.right, box.bottom].map(Math.round) }
}

async function fit(page, expectedLift) {
  // W18-587 adds space on phones except under a keyboard. The fixed 8 px
  // assertion in workspace-baseline.mjs still runs separately and is unmodified.
  await page.waitForFunction(
    (lift) => {
      const stack = document.querySelector('.interaction-window-stack')?.getBoundingClientRect()
      const editor = document.querySelector('.composer .composer-input')?.getBoundingClientRect()
      return stack && editor && Math.abs(editor.top - stack.bottom - 8 - lift) < 2
    },
    expectedLift,
    { timeout: 4000 },
  )
  await frames(page)
  const state = await page.evaluate(() => {
    const box = (q) => document.querySelector(q).getBoundingClientRect()
    const editor = document.querySelector('.composer-editor textarea')
    return {
      gap: box('.composer .composer-input').top - box('.interaction-window-stack').bottom,
      mobile: !!document.querySelector('.workspace.mobile-layout'),
      overflow: document.documentElement.scrollWidth - document.documentElement.clientWidth,
      focus: editor === document.activeElement,
      scroll: [
        scrollY,
        document.querySelector('.thread-list').scrollTop,
        document.querySelector('.transcript').scrollTop,
        editor.scrollTop,
      ],
      assets: performance
        .getEntriesByType('resource')
        .filter((e) => /\/assets\/[^/]+\.(js|css)$/.test(new URL(e.name).pathname)).length,
    }
  })
  assert.ok(Math.abs(state.gap - 8 - expectedLift) < 2)
  assert.equal(state.overflow, 0)
  assert.ok(state.assets > 0)
  return state
}

async function audit(page) {
  const report = await page.evaluate(async () => {
    const { violations, incomplete, passes } = await window.axe.run(document, {
      runOnly: { type: 'tag', values: ['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa'] },
    })
    return {
      passes: passes.length,
      manual: incomplete.map(({ id, nodes }) => [id, nodes.map((n) => n.target)]),
      violations: violations.map(({ id, nodes }) => [id, nodes.map((n) => n.target)]),
    }
  })
  assert.deepEqual(report.violations, [])
  return report
}

for (const [hasTouch, dimensions] of [
  [false, desktop],
  [true, touch],
]) {
  test(
    'FE13.11 long draft, dock, tab focus, contrast and accessible names on ' +
      (hasTouch ? 'touch' : 'desktop'),
    () =>
      withWorkspaceFixture(
        async (ctx) => {
          const { page } = ctx
          const { input, dock, verify } = await open(ctx, hasTouch)
          await page.evaluate(axe.source)
          for (const theme of ['light', 'dark']) {
            if (theme === 'dark') {
              await page.setViewportSize({ width: 1360, height: 840 })
              await page.locator('.rail-footer .rail-theme-picker select').selectOption('dark')
            }
            await page.waitForFunction((value) => document.documentElement.dataset.theme === value, theme)
            await input.focus()
            for (const [width, height] of dimensions) {
              const mobile = width <= 760 || (hasTouch && width <= 1024 && height <= 600 && width > height)
              const lift = mobile ? Math.max(0, Math.min(56, (height - 400) / 5)) : 0
              await page.setViewportSize({ width, height })
              const state = await fit(page, lift)
              const controls = [input, ...['查看详情', '拒绝', '同意本次'].map((name) => button(dock, name))]
              const samples = await Promise.all(controls.map((el) => el.evaluate(sample)))
              const report = await audit(page)
              if (process.env.CODEX_RC_SCREENSHOT_DIR) {
                const file = [engine, theme, width, height].join('-') + '.png'
                await page.screenshot({
                  path: resolve(process.env.CODEX_RC_SCREENSHOT_DIR, file),
                  animations: 'disabled',
                  caret: 'hide',
                })
              }
              console.log(JSON.stringify({ engine, theme, width, height, hasTouch, state, samples, report }))
              assert.equal(state.mobile, mobile)
              assert.equal(state.focus, true)
              assert.equal(state.scroll[0], 0)
              assert.equal(await input.inputValue(), draft)
              for (const entry of samples) {
                assert.ok(entry.visible && entry.hit)
                assert.ok(entry.ratio >= 4.5)
              }
              await page.keyboard.press('Tab')
              assert.ok(
                await page.evaluate(() => document.activeElement.matches('.composer button:focus-visible')),
              )
              await page.keyboard.press('Shift+Tab')
              assert.ok(await input.evaluate((el) => el === document.activeElement))
            }
          }
          await button(dock, '关闭待处理交互')[hasTouch ? 'tap' : 'click']()
          await dock.waitFor({ state: 'detached' })
          await page.setViewportSize(hasTouch ? { width: 844, height: 300 } : { width: 1280, height: 800 })
          await frames(page)
          const reader = await page.locator('.transcript').evaluate(sample)
          assert.ok(reader.hit && reader.visible)
          assert.equal(await input.inputValue(), draft)
          verify()
        },
        { hasTouch, viewport: { width: dimensions[0][0], height: dimensions[0][1] } },
      ),
  )
}

test('FE13.11 keyboard avoids the long draft and keeps the approval dock reachable during rotation', () =>
  withWorkspaceFixture(
    async (ctx) => {
      const { page } = ctx
      const { input, dock, verify } = await open(ctx, true)
      for (const [width, height, reduced, top] of [
        [320, 568, 380, 0],
        [390, 844, 456, 24],
        [430, 932, 516, 0],
        [844, 390, 266, 0],
      ]) {
        await page.setViewportSize({ width, height })
        const lift = Math.max(0, Math.min(56, (height - 400) / 5))
        await fit(page, lift)
        await input.focus()
        await input.press('Control+End')
        await page.evaluate(
          ({ reduced, top }) => {
            Object.defineProperty(visualViewport, 'height', { configurable: true, value: reduced })
            Object.defineProperty(visualViewport, 'offsetTop', { configurable: true, value: top })
            visualViewport.dispatchEvent(new Event('resize'))
            visualViewport.dispatchEvent(new Event('scroll'))
          },
          { reduced, top },
        )
        await page.locator('html.rc-keyboard-open').waitFor()
        const state = await fit(page, 0)
        const samples = await Promise.all(
          [input, button(dock, '同意本次'), button(dock, '拒绝')].map((el) => el.evaluate(sample)),
        )
        const caret = await input.evaluate((el) => ({
          end: el.selectionEnd === el.value.length && el.selectionStart === el.value.length,
          bottom: el.scrollHeight - el.clientHeight - el.scrollTop,
          scroll: el.scrollTop,
          height: el.clientHeight,
        }))
        console.log(JSON.stringify({ engine, width, height, reduced, top, state, samples, caret }))
        assert.equal(state.focus, true)
        assert.equal(state.scroll[0], 0)
        assert.equal(await input.inputValue(), draft)
        assert.ok(caret.end)
        assert.ok(Math.abs(caret.bottom) <= 2)
        for (const entry of samples) assert.ok(entry.visible && entry.hit)
        await page.evaluate(() => {
          delete visualViewport.height
          delete visualViewport.offsetTop
          visualViewport.dispatchEvent(new Event('resize'))
        })
        await page.locator('html.rc-keyboard-open').waitFor({ state: 'detached' })
        const restored = await fit(page, lift)
        assert.equal(restored.focus, true)
        assert.equal(await input.inputValue(), draft)
      }
      verify()
    },
    { hasTouch: true, viewport: { width: 320, height: 568 } },
  ))

if (engine === 'chromium') {
  test('long session and device names at 20px leave controls inside simulated safe areas', () =>
    withWorkspaceFixture(
      async (ctx) => {
        const { page, targets, a } = ctx
        page.setDefaultTimeout(8000)
        ctx.updateAttention(false, undefined, false)
        a.title = '项目 A ' + '长会话标题'.repeat(12) + 'unbroken'.repeat(20)
        targets[0].label = '目标设备' + 'device'.repeat(20)
        await loginWorkspace(ctx)
        await page.addStyleTag({
          content: '.chat-header h2,.thread-title,.composer textarea {font-size:20px !important}',
        })
        await page.locator('.thread-row').filter({ hasText: a.title }).tap()
        const input = page.getByLabel('会话消息输入', { exact: true })
        await input.fill(draft)
        await input.press('Control+End')
        const cdp = await page.context().newCDPSession(page)
        try {
          for (const [width, height, top, side, bottom] of [
            [320, 568, 24, 0, 24],
            [844, 390, 0, 40, 24],
            [390, 844, 24, 0, 24],
            [768, 1024, 0, 0, 0],
          ]) {
            await page.setViewportSize({ width, height })
            await cdp.send('Emulation.setSafeAreaInsetsOverride', {
              insets: { top, left: side, right: side, bottom },
            })
            await frames(page)
            const header = page.locator('.chat-header')
            assert.equal(await header.locator('h2').textContent(), a.title)
            for (const el of [
              header.locator('h2'),
              button(header, '工作计划'),
              button(header, '当前会话更多操作'),
              input,
              page.locator('.composer .send'),
            ]) {
              const {
                visible,
                hit,
                box: [left, y, right, end],
              } = await el.evaluate(sample)
              assert.ok(visible && hit)
              assert.ok(
                left >= side && right <= width - side && y >= top && end <= height - bottom,
                JSON.stringify({ width, left, y, right, end }),
              )
            }
            assert.equal(await page.evaluate(() => document.documentElement.scrollWidth - innerWidth), 0)
            assert.equal(await input.inputValue(), draft)
            if (process.env.CODEX_RC_SCREENSHOT_DIR)
              await page.screenshot({
                path: resolve(process.env.CODEX_RC_SCREENSHOT_DIR, 'safe-area-' + width + '.png'),
                animations: 'disabled',
                caret: 'hide',
              })
          }
          assert.deepEqual([ctx.commandWrites, ctx.interactionWrites, ctx.lifecycleWrites], [[], [], []])
        } finally {
          await cdp.detach()
        }
      },
      { hasTouch: true, viewport: { width: 390, height: 844 } },
    ))
}
