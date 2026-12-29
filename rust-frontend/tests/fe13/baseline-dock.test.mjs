import assert from 'node:assert/strict'
import test from 'node:test'
import { withWorkspaceFixture } from '../workspace/fixture.mjs'
import { loginWorkspace } from '../workspace/login.mjs'
import { presentQuestions } from '../workspace/question-cards.mjs'

const button = (scope, name) => scope.getByRole('button', { name, exact: true })
const draft = '临界布局草稿'
function observe(ctx) {
  ctx.page.setDefaultTimeout(4000)
  const errors = []
  ctx.page.on('pageerror', (error) => errors.push(error.name))
  ctx.page.on('console', (message) => {
    if (message.type() === 'error' && /ResizeObserver/.test(message.text())) errors.push('ResizeObserver')
  })
  return () => {
    assert.deepEqual(errors, [])
    assert.deepEqual([ctx.interactionWrites, ctx.windowWrites, ctx.commandWrites], [[], [], []])
  }
}

async function chat(ctx, touch = false) {
  const { page } = ctx
  await loginWorkspace(ctx)
  const row = ctx.sessionRow('项目 A').locator('.thread-row')
  if (touch) await row.tap()
  else await row.click()
  await page.getByText('项目 A 最近消息', { exact: true }).waitFor()
  await page.getByRole('region', { name: '待处理交互', exact: true }).waitFor()
  const editor = page.getByLabel('会话消息输入', { exact: true })
  await editor.fill(draft)
  return editor
}

// W18-584–590 use the actual topmost obstruction and a base clearance of 8px.
// A mobile surface adds (available height - 400) / 5, clamped to [0,56].
// Expectations below are explicit, independent of CSS custom properties and measured margins.
async function anchored(
  page,
  { mobile, lift, height = page.viewportSize().height, top = 0, keyboard = false },
) {
  const result = await page.waitForFunction(
    ({ mobile, lift, height, top, keyboard }) => {
      const root = document.querySelector('.workspace')
      const editor = document.querySelector('.composer .composer-input')
      const panel = document.querySelector('.interaction-window-stack')
      const close = panel?.querySelector('[aria-label="关闭待处理交互"]')
      if (!root || !editor || !close) return
      const frame = root.getBoundingClientRect()
      if (
        root.classList.contains('mobile-layout') !== mobile ||
        document.documentElement.classList.contains('rc-keyboard-open') !== keyboard ||
        Math.abs(frame.top - top) >= 1 ||
        Math.abs(frame.height - height) >= 1
      )
        return
      const field = editor.getBoundingClientRect()
      const dock = panel.getBoundingClientRect()
      const obstacles = [
        ...document.querySelectorAll('.composer :is(.attachment-preview,.attached-files,.attachment-error)'),
      ].map((el) => el.getBoundingClientRect().top)
      const anchor = Math.min(top + height, field.top, ...obstacles)
      // The editor can be fractional. Round its edge toward the free space before
      // checking subpixel steps at 400/401 and 679/680 rather than rounding the lift.
      if (Math.abs(Math.floor(anchor + 0.001) - dock.bottom - 8 - lift) > 0.05) return
      const start = Math.max(8, field.left),
        end = Math.min(innerWidth - 8, field.right)
      // The editor can move to the new row before the next ResizeObserver
      // delivery has recentered the dock horizontally.
      const center = (dock.left + dock.right - start - end) / 2
      if (Math.abs(center) >= 1 || Math.abs(dock.width - Math.min(560, end - start)) >= 1) return
      const target = close.getBoundingClientRect()
      const hit = document.elementFromPoint(target.left + target.width / 2, target.top + target.height / 2)
      return {
        anchor,
        left: dock.left,
        bottom: dock.bottom,
        top: dock.top,
        height: dock.height,
        width: dock.width,
        span: end - start,
        center,
        inside: dock.left >= 7.99 && dock.right <= innerWidth - 7.99,
        hit: close.contains(hit),
        overflow: document.documentElement.scrollWidth - innerWidth,
      }
    },
    { mobile, lift, height, top, keyboard },
    { timeout: 4000 },
  )
  const box = await result.jsonValue()
  await result.dispose()
  assert.ok(box.bottom <= box.anchor - 8 + 0.05 && box.top >= top + 8 - 0.05)
  assert.ok(box.inside && box.width > 0 && box.width <= 560 && box.height > 0 && box.height <= 500)
  assert.ok(Math.abs(box.center) < 1 && Math.abs(box.width - Math.min(560, box.span)) < 1)
  assert.ok(box.hit, 'The close control must remain accessible at its visible center')
  assert.equal(box.overflow, 0)
  return box
}

const desktop = [
  [1280, 800, false, 0],
  [1920, 1080, false, 0],
  [1360, 840, false, 0],
  [761, 840, false, 0],
  [760, 840, true, 56],
  [759, 840, true, 56],
  [761, 840, false, 0],
  [390, 399, true, 0],
  [391, 400, true, 0],
  [392, 401, true, 0.2],
  [393, 405, true, 1],
  [394, 560, true, 32],
  [395, 675, true, 55],
  [396, 679, true, 55.8],
  [397, 680, true, 56],
  [398, 681, true, 56],
]
const touch = [
  [390, 844, true, 56],
  [320, 680, true, 56],
  // W07-064: some keyboards resize both viewports at the same width.
  // Changing width resets the pre-edit baseline, even at the same final height.
  [320, 571, true, 34.2],
  [320, 570, true, 0, true],
  [320, 568, true, 0, true],
  [375, 812, true, 56],
  [320, 568, true, 33.6],
  [430, 932, true, 56],
  [844, 390, true, 0],
  [1024, 768, false, 0],
  [1024, 600, true, 0, true],
  [768, 1024, false, 0],
  [1024, 600, true, 40],
  [1025, 600, false, 0],
  [1024, 601, false, 0],
  [844, 300, true, 0],
  [760, 840, true, 56],
]
for (const [name, hasTouch, dimensions] of [
  ['mouse', false, desktop],
  ['touch', true, touch],
]) {
  test(
    'FE13.11 W07-058/059/060 W18-584/590 absolute dock bounds and editor focus across ' +
      name +
      ' layout changes',
    () =>
      withWorkspaceFixture(
        async (ctx) => {
          const { page } = ctx
          const check = observe(ctx)
          const editor = await chat(ctx, hasTouch)
          for (const [width, height, mobile, lift, keyboard = false] of dimensions) {
            await page.setViewportSize({ width, height })
            try {
              await anchored(page, { mobile, lift, keyboard })
            } catch (cause) {
              throw new Error(name + ' ' + width + '×' + height + ' expected clearance ' + (8 + lift), {
                cause,
              })
            }
            assert.ok(await editor.evaluate((el) => el === document.activeElement))
            assert.equal(await editor.inputValue(), draft)
            check()
          }
        },
        { hasTouch, viewport: hasTouch ? { width: 390, height: 844 } : { width: 1280, height: 800 } },
      ),
  )
}

async function visual(page, height, offsetTop = 0) {
  await page.evaluate(
    ({ height, offsetTop }) => {
      const viewport = window.visualViewport
      if (height)
        Object.defineProperties(viewport, {
          height: { value: height, configurable: true },
          offsetTop: { value: offsetTop, configurable: true },
        })
      else {
        delete viewport.height
        delete viewport.offsetTop
      }
      viewport.dispatchEvent(new Event('resize'))
    },
    { height, offsetTop },
  )
}

async function paste(editor, invalid) {
  const prevented = await editor.evaluate((el, invalid) => {
    const data = new DataTransfer()
    data.items.add(
      invalid
        ? new File(['invalid image'], 'bad.png', { type: 'image/png' })
        : new File(['sample'], 'tiny.txt', { type: 'text/plain' }),
    )
    const event = new Event('paste', { bubbles: true, cancelable: true })
    Object.defineProperty(event, 'clipboardData', { value: data })
    el.dispatchEvent(event)
    return event.defaultPrevented
  }, invalid)
  assert.ok(prevented)
}

test('FE13.11 W07-064 W18-586 attachments, rejection and 109/110px keyboard boundary keep the dock clear', () =>
  withWorkspaceFixture(
    async (ctx) => {
      const { page } = ctx
      const check = observe(ctx)
      const editor = await chat(ctx)
      const normal = { mobile: true, lift: 56 }
      const before = await anchored(page, normal)
      const error = page.locator('.composer .attachment-error[role="alert"]')
      await paste(editor, true)
      await error.waitFor()
      assert.equal(await error.innerText(), '无法解码图片，请检查文件。')
      assert.ok((await anchored(page, normal)).bottom < before.bottom)
      await paste(editor, false)
      await button(page, '移除文件 tiny.txt').waitFor()
      await error.waitFor({ state: 'detached' })
      const file = await anchored(page, normal)
      assert.ok(file.bottom < before.bottom)
      await paste(editor, true)
      await error.waitFor()
      const both = await anchored(page, normal)
      assert.ok(both.bottom < file.bottom)
      for (const [height, keyboard, lift] of [
        [731, false, 56],
        [730, true, 0],
        [560, true, 0],
      ]) {
        await visual(page, height, 12)
        await anchored(page, { height, top: 12, mobile: true, keyboard, lift })
        assert.ok(await editor.evaluate((el) => el === document.activeElement))
      }
      await visual(page)
      assert.equal((await anchored(page, normal)).bottom, both.bottom)
      assert.equal(await editor.inputValue(), draft)
      assert.equal(await error.innerText(), '无法解码图片，请检查文件。')
      assert.equal(await page.locator('.attached-file').count(), 1)
      check()
    },
    { hasTouch: true, viewport: { width: 760, height: 840 } },
  ))

test('FE13.11 W18-587,594,596 an expanded text reply keeps the actual workspace edge as the keyboard moves', () =>
  withWorkspaceFixture(
    async (ctx) => {
      const { page } = ctx
      const check = observe(ctx)
      ctx.updateAttention(false, undefined, false)
      await loginWorkspace(ctx)
      presentQuestions(
        ctx,
        [{ id: 'scope', header: '范围', question: '核对范围', isOther: true, options: [] }],
        true,
      )
      const dock = page.locator('.interaction-window-stack')
      const enter = button(dock, '输入')
      await enter.waitFor()
      // No visible editor on the list. Before answering, the keyboard is
      // absent and the full 56px lift applies to the viewport fallback.
      assert.equal(await page.locator('.composer-input:visible').count(), 0)
      await page.waitForFunction(() => {
        const panel = document.querySelector('.interaction-window-stack').getBoundingClientRect()
        return Math.abs(panel.bottom - (844 - 8 - 56)) < 1 && panel.left >= 8 && panel.right <= 390 - 8
      })
      await enter.tap()
      const answer = dock.getByPlaceholder('输入其他操作或答案')
      await answer.fill('作答草稿')
      for (const [height, top] of [
        [844, 0],
        [560, 12],
        [505, 41],
        [844, 0],
      ]) {
        await visual(page, height === 844 ? 0 : height, top)
        await page.waitForFunction(
          ({ height, top }) => {
            const frame = document.querySelector('.workspace').getBoundingClientRect()
            const panel = document.querySelector('.interaction-window-stack').getBoundingClientRect()
            return (
              Math.abs(frame.top - top) < 1 &&
              Math.abs(frame.height - height) < 1 &&
              Math.abs(panel.bottom - (top + height - 8)) < 1
            )
          },
          { height, top },
          { timeout: 4000 },
        )
        assert.ok(
          await answer.evaluate((el) => {
            const field = el.getBoundingClientRect()
            const body = el.closest('.dialog-body').getBoundingClientRect()
            const action = el
              .closest('.question-list')
              .querySelector(':scope > button')
              .getBoundingClientRect()
            return (
              el === document.activeElement &&
              field.top >= body.top - 1 &&
              field.bottom <= body.bottom + 1 &&
              action.top >= body.top - 1 &&
              action.bottom <= body.bottom + 1 &&
              window.scrollY === 0
            )
          }),
        )
        assert.equal(await answer.inputValue(), '作答草稿')
        check()
      }
    },
    { hasTouch: true, viewport: { width: 390, height: 844 } },
  ))

test('FE13.11 W18-589 moving the list divider re-centres the dock without a viewport resize', () =>
  withWorkspaceFixture(async (ctx) => {
    const { page } = ctx
    const check = observe(ctx)
    const editor = await chat(ctx)
    const normal = { mobile: false, lift: 0 }
    const before = await anchored(page, normal)
    const divider = page.getByRole('separator', { name: '调整会话列表宽度' })
    const width = () => divider.getAttribute('aria-valuenow')
    assert.equal(await width(), '372')
    await divider.press('ArrowRight')
    assert.equal(await width(), '384')
    const after = await anchored(page, normal)
    assert.equal(after.left - before.left, 6)
    await divider.press('ArrowLeft')
    assert.equal(await width(), '372')
    assert.equal((await anchored(page, normal)).left, before.left)
    assert.equal(await editor.inputValue(), draft)
    check()
  }))

test('FE13.11 W18-561,563 dismissing the 760px dock returns focus to the same draft without a decision', () =>
  withWorkspaceFixture(
    async (ctx) => {
      const { page } = ctx
      const check = observe(ctx)
      const editor = await chat(ctx)
      await anchored(page, { mobile: true, lift: 56 })
      const close = button(page, '关闭待处理交互')
      await close.focus()
      await close.press('Escape')
      await close.waitFor({ state: 'detached', timeout: 4000 })
      await page.waitForFunction(
        () => document.activeElement?.matches('.composer-editor textarea'),
        undefined,
        { timeout: 4000 },
      )
      assert.equal(await editor.inputValue(), draft)
      assert.equal(await page.evaluate(() => document.documentElement.scrollTop), 0)
      check()
    },
    { viewport: { width: 760, height: 840 } },
  ))
