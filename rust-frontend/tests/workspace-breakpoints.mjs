// Use actual responsive media and theme changes. Only keyboard bounds are synthetic.
import assert from 'node:assert/strict'
import { engine } from './fixture-browser.mjs'
import { withWorkspaceFixture } from './workspace/fixture.mjs'
import { loginWorkspace } from './workspace/login.mjs'

// Expected layout is independent of the implementation's matchMedia query.
// Keep 761 -> 760 -> 761 in the same focused editor, then rotate the tablet.
const sizes = [
  [761, 840, 'wide'],
  [760, 840, 'phone'],
  [761, 840, 'wide'],
  [844, 601, 'wide'],
  [844, 600, 'touch'],
  [768, 1024, 'wide'],
  [1024, 768, 'wide'],
  [844, 390, 'touch'],
  [844, 300, 'touch'],
  [320, 680, 'phone'],
  [375, 812, 'phone'],
  [390, 844, 'phone'],
  [430, 932, 'phone'],
  [1280, 800, 'wide'],
  [1920, 1080, 'wide'],
]

function placeKeyboard(height) {
  const view = window.visualViewport
  if (height) {
    Object.defineProperties(view, {
      height: { value: height, configurable: true },
      offsetTop: { value: 23, configurable: true },
    })
  } else {
    delete view.height
    delete view.offsetTop
  }
  view.dispatchEvent(new Event('resize'))
}

function usable({ compact, theme, keyboard }) {
  const root = document.documentElement
  const workspace = document.querySelector('.workspace')
  const editor = document.querySelector('.composer textarea')
  const send = document.querySelector('.composer button.send:enabled')
  const list = document.querySelector('.workspace > .sessions')
  const viewport = window.visualViewport
  // A locator action may scroll the page to reveal an occluded control.
  const hit = (element) => {
    if (!element) return false
    const { left, right, top, bottom } = element.getBoundingClientRect()
    return (
      left >= -1 &&
      right <= innerWidth + 1 &&
      top >= viewport.offsetTop - 1 &&
      bottom <= viewport.offsetTop + viewport.height + 1 &&
      element.contains(document.elementFromPoint((left + right) / 2, (top + bottom) / 2))
    )
  }
  return (
    workspace.classList.contains('mobile-layout') === compact &&
    (list.offsetWidth === 0) === compact &&
    root.classList.contains('rc-keyboard-open') === keyboard &&
    (!keyboard ||
      Math.abs(workspace.getBoundingClientRect().bottom - (viewport.height + viewport.offsetTop)) <= 1) &&
    (!keyboard || document.querySelector('.status-strip')?.offsetHeight === 0) &&
    matchMedia('(prefers-reduced-motion: reduce)').matches &&
    root.dataset.theme === theme &&
    document.querySelector('meta[name=color-scheme]').content === theme &&
    document.querySelector('meta[name=theme-color]').content ===
      getComputedStyle(root).getPropertyValue('--browser-chrome').trim() &&
    root.scrollWidth === root.clientWidth &&
    document.activeElement === editor &&
    hit(editor) &&
    hit(send) &&
    getComputedStyle(send)
      .transitionDuration.split(',')
      .every((t) => parseFloat(t) <= 0.00001)
  )
}

for (const touch of [false, true])
  await withWorkspaceFixture(
    async (ctx) => {
      const { page, controls, sessionRow, reads } = ctx
      ctx.updateAttention(false, undefined, false)
      await loginWorkspace(ctx)
      await page.locator('.rail-footer .rail-theme-picker select').selectOption('system')
      const row = sessionRow('项目 A').locator('.thread-row')
      if (touch) await row.tap()
      else await row.click()
      await controls.waitForLiveSelection('east', 'shared')
      await page.getByText('项目 A 最近消息', { exact: true }).waitFor()
      const editor = page.getByLabel('会话消息输入', { exact: true })
      await editor.focus()
      await page.keyboard.insertText('边界切换草稿')
      await page.keyboard.press('Shift+ArrowLeft')
      await page.keyboard.press('Shift+ArrowLeft')
      await page.locator('.composer button.send:enabled').waitFor()
      const start = reads.length
      const subscribed = controls.liveSelection
      assert.equal(
        await page.evaluate(() => matchMedia('(pointer: coarse) and (hover: none)').matches),
        touch,
      )
      let checked = 0
      for (const [index, [width, height, mode]] of sizes.entries()) {
        const compact = mode === 'phone' || (mode === 'touch' && touch)
        const theme = index % 2 ? 'light' : 'dark'
        await page.setViewportSize({ width, height })
        await page.emulateMedia({ colorScheme: theme, reducedMotion: 'reduce' })
        const keyboard = touch && compact && height >= 390
        for (const visible of keyboard ? [0, height === 390 ? 220 : 315, 0] : [0]) {
          if (keyboard) await page.evaluate(placeKeyboard, visible)
          const scope = { engine, touch, width, height, theme, compact, keyboard: !!visible }
          await page.waitForFunction(usable, scope, { timeout: 4000 }).catch((error) => {
            throw new Error(JSON.stringify(scope), { cause: error })
          })
          assert.deepEqual(await editor.evaluate((el) => [el.value, el.selectionStart, el.selectionEnd]), [
            '边界切换草稿',
            4,
            6,
          ])
          checked++
        }
      }
      assert.equal(controls.mostSockets, 1)
      assert.equal(controls.liveSelection, subscribed, 'Unexpected replacement of the chat subscription')
      assert.deepEqual(
        reads.slice(start).filter((path) => path.endsWith('/auth/session') || path.endsWith('/transcript')),
        [],
      )
      assert.equal(ctx.commandWrites.length + ctx.interactionWrites.length + ctx.lifecycleWrites.length, 0)
      console.log(
        JSON.stringify({
          engine,
          touch,
          checked,
          reads: reads.length - start,
          sockets: controls.mostSockets,
        }),
      )
    },
    { hasTouch: touch },
  )
