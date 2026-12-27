import { pasteImage } from './clipboard-images.mjs'
import assert from 'node:assert/strict'
import { engine } from './fixture-browser.mjs'
import { withWorkspaceFixture } from './workspace/fixture.mjs'
import { loginWorkspace } from './workspace/login.mjs'

await withWorkspaceFixture(
  async (context) => {
    const { page, sessionRow, commandWrites, interactionWrites, lifecycleWrites, updateAttention, controls } =
      context
    const workspace = page.locator('.workspace')
    const list = workspace.locator(':scope > .sessions')
    const chat = workspace.locator(':scope > .chat')
    const rail = workspace.locator(':scope > .rail')
    const back = page.getByRole('button', { name: '返回会话列表', exact: true })
    const composer = page.getByRole('textbox', { name: '会话消息输入', exact: true })
    const banner = page.getByRole('region', { name: '待处理交互', exact: true })
    const dialog = page.getByRole('dialog', { name: '会话管理', exact: true })
    await loginWorkspace(context)
    assert.equal(await page.evaluate(() => matchMedia('(pointer: coarse) and (hover: none)').matches), true)
    await banner.getByRole('button', { name: '关闭待处理交互' }).click()
    await banner.waitFor({ state: 'detached' })
    await sessionRow('项目 A').locator('.thread-row').click()
    await composer.waitFor()
    await composer.fill('横竖屏保留的合成草稿')

    await composer.evaluate((el) => el.setSelectionRange(2, 5))
    async function assertSelection() {
      assert.deepEqual(await composer.evaluate((el) => [el.selectionStart, el.selectionEnd]), [2, 5])
    }
    async function assertFullSizeChat() {
      await page.locator('.workspace.mobile-layout.mobile-chat').waitFor()
      assert.equal(await list.isVisible(), false)
      assert.equal(await rail.count(), 0)
      assert.equal(await page.getByRole('separator').count(), 0)
      await back.waitFor()
      await composer.waitFor()
      await page.waitForFunction(() => {
        const frame = document.querySelector('.workspace')
        const pane = frame.querySelector(':scope > .chat')
        const bounds = pane.getBoundingClientRect()
        const outer = frame.getBoundingClientRect()
        const transcript = pane.querySelector('.transcript')
        const input = pane.querySelector('textarea').getBoundingClientRect()
        const viewport = window.visualViewport
        return (
          Math.abs(bounds.left - outer.left) <= 1 &&
          Math.abs(bounds.width - outer.width) <= 1 &&
          Math.abs(bounds.height - outer.height) <= 1 &&
          transcript.clientHeight > 48 &&
          input.left >= outer.left - 1 &&
          input.right <= outer.right + 1 &&
          input.top >= outer.top - 1 &&
          input.bottom <=
            Math.min(outer.bottom, (viewport?.offsetTop ?? 0) + (viewport?.height ?? innerHeight)) + 1
        )
      })
    }
    await assertFullSizeChat()
    for (const size of [
      { width: 844, height: 390 },
      { width: 932, height: 430 },
      { width: 390, height: 844 },
      { width: 844, height: 300 },
    ]) {
      await page.setViewportSize(size)
      await assertFullSizeChat()
      await assertSelection()
      assert.equal(await composer.inputValue(), '横竖屏保留的合成草稿')
      assert.equal(await page.getByRole('heading', { name: '项目 A', exact: true }).isVisible(), true)
    }

    // Safari's soft keyboard may reduce only the visual viewport, not the
    // CSS layout viewport. Keep the single pane and the focused editor visible.
    await page.setViewportSize({ width: 844, height: 390 })
    await composer.focus()
    const strip = page.locator('.session-status-bar')
    assert.ok(await strip.isVisible(), 'focus alone must not hide the status strip')
    await page.evaluate(() => {
      Object.defineProperties(window.visualViewport, {
        height: { value: 230, configurable: true },
        offsetTop: { value: 25, configurable: true },
      })
      window.visualViewport.dispatchEvent(new Event('resize'))
    })
    await page.waitForFunction(() => {
      const frame = document.querySelector('.workspace.mobile-layout.mobile-chat')
      const field = frame?.querySelector('.composer textarea')?.getBoundingClientRect()
      const viewport = window.visualViewport
      return (
        frame &&
        field &&
        Math.abs(frame.clientHeight - viewport.height) <= 1 &&
        field.top >= viewport.offsetTop &&
        field.bottom <= viewport.offsetTop + viewport.height + 1
      )
    })
    assert.equal(await composer.inputValue(), '横竖屏保留的合成草稿')
    await assertSelection()
    assert.ok(await composer.evaluate((el) => el === document.activeElement))
    assert.ok(await strip.isHidden(), 'hide the strip while the landscape keyboard is open')
    await page.evaluate(() => {
      delete window.visualViewport.height
      delete window.visualViewport.offsetTop
      window.visualViewport.dispatchEvent(new Event('resize'))
    })
    await assertFullSizeChat()

    await strip.waitFor({ state: 'visible' })
    // Pending questions stay above the composer and can expand without
    // displacing the chat or changing the text draft.
    updateAttention(false)
    await banner.waitFor({ state: 'detached' })
    controls.questionMode = true
    updateAttention(true, 'landscape-question')
    const viewQuestion = banner.getByRole('button', { name: '查看', exact: true })
    await viewQuestion.waitFor()
    const assertInteractionBounds = () =>
      page.waitForFunction(() => {
        const panel = document.querySelector('.interaction-window-stack')?.getBoundingClientRect()
        const editor = document.querySelector('.composer .composer-input')?.getBoundingClientRect()
        return (
          panel &&
          editor &&
          panel.left >= 0 &&
          panel.right <= innerWidth + 1 &&
          panel.top >= 0 &&
          panel.bottom <= editor.top + 1
        )
      })
    await assertInteractionBounds()
    await viewQuestion.click()
    await banner.getByRole('button', { name: /^继续测试/ }).waitFor()
    await assertInteractionBounds()
    await banner.getByRole('button', { name: '收起交互面板' }).click()
    await banner.getByRole('button', { name: '关闭待处理交互' }).click()
    await banner.waitFor({ state: 'detached' })
    assert.equal(await composer.inputValue(), '横竖屏保留的合成草稿')
    updateAttention(false)
    await assertSelection()
    controls.questionMode = false

    // Session management remains reachable and fits the landscape viewport.
    await page.getByRole('button', { name: '当前会话更多操作', exact: true }).click()
    await dialog.waitFor()
    assert.ok(
      await dialog.evaluate((node) => {
        const rect = node.getBoundingClientRect()
        return (
          rect.left >= 0 && rect.right <= innerWidth + 1 && rect.top >= 0 && rect.bottom <= innerHeight + 1
        )
      }),
    )
    await dialog.getByRole('button', { name: '关闭会话管理', exact: true }).click()
    await assertFullSizeChat()
    await back.click()
    await list.waitFor()
    assert.equal(await chat.isVisible(), false)
    assert.equal(await rail.count(), 0)
    assert.equal(await page.getByRole('separator').count(), 0)
    const drawerButton = page.getByRole('button', { name: '展开导航侧栏', exact: true })
    await drawerButton.click()
    const drawer = page.getByRole('dialog', { name: '导航侧栏' })
    await drawer.waitFor()
    assert.equal(await drawer.locator('.rail-toggle').count(), 0)
    await page.mouse.click(page.viewportSize().width - 12, 100)
    await drawer.waitFor({ state: 'detached' })
    await sessionRow('项目 A').locator('.thread-row').click()
    await assertFullSizeChat()
    // Returning to a thread renders its layout before the saved draft is verified.
    await composer.and(page.locator(':enabled')).waitFor()
    assert.equal(await composer.inputValue(), '横竖屏保留的合成草稿')
    await page.reload()
    await assertFullSizeChat()

    // A tablet with sufficient height retains the normal three-column layout.
    await page.setViewportSize({ width: 1024, height: 768 })
    await page.getByRole('separator', { name: '调整会话列表宽度' }).waitFor()
    assert.equal(await list.isVisible(), true)
    assert.equal(await chat.isVisible(), true)
    assert.equal(await rail.isVisible(), true)
    assert.equal(await back.isVisible(), false)
    await page.setViewportSize({ width: 844, height: 390 })
    await assertFullSizeChat()
    await back.click()
    await page.reload()
    await list.waitFor()
    await sessionRow('项目 A').waitFor()
    assert.equal(await workspace.evaluate((node) => node.classList.contains('mobile-chat')), false)
    assert.equal(await chat.isVisible(), false)
    assert.equal(commandWrites.length, 0)
    assert.equal(interactionWrites.length, 0)
    assert.equal(lifecycleWrites.length, 0)
  },
  { hasTouch: true, viewport: { width: 390, height: 844 } },
)
console.log('PASS touch landscape, rotation, draft, navigation, reload and tablet layout: ' + engine)

await withWorkspaceFixture(
  async (ctx) => {
    const { page, sessionRow, commandWrites } = ctx
    await loginWorkspace(ctx)
    await page.getByRole('button', { name: '关闭待处理交互' }).click()
    await sessionRow('项目 A').locator('.thread-row').click()
    const input = page.getByLabel('会话消息输入')
    const draft = '带附件的草稿\n第二行\n第三行\n最后一行'
    await input.fill(draft)
    await pasteImage(input)
    await page.getByRole('button', { name: '预览图片 1' }).waitFor()
    await input.focus()
    await input.evaluate((el) => el.setSelectionRange(el.value.length, el.value.length))
    // Standalone mobile windows can resize both viewports together during the IME animation.
    const strip = page.locator('.session-status-bar')
    for (const height of [756, 594, 350, 812]) {
      await page.setViewportSize({ width: 375, height })
      await page.waitForFunction((h) => document.querySelector('.workspace').offsetHeight === h, height)
      assert.equal(
        await strip.isHidden(),
        height <= 594,
        'keyboard with matching inner and visual heights: ' + height,
      )
      const bottom = await page.locator('.composer').evaluate((el) => el.getBoundingClientRect().bottom)
      if (height <= 594) assert.ok(Math.abs(bottom - height) < 2, 'hidden footer must leave no gap')
      assert.equal(await input.inputValue(), draft)
    }
    // A zoomed viewport alone should not look like a keyboard.
    for (const height of [406, 175, 406]) {
      await page.evaluate((h) => {
        Object.defineProperties(window.visualViewport, {
          scale: { value: 2, configurable: true },
          height: { value: h, configurable: true },
        })
        window.visualViewport.dispatchEvent(new Event('resize'))
      }, height)
      await page.waitForFunction(() => !document.documentElement.classList.contains('rc-mobile-viewport'))
      await strip.waitFor({ state: height === 175 ? 'hidden' : 'visible', timeout: 3000 })
    }
    await page.evaluate(() => {
      delete window.visualViewport.scale
    })
    for (const height of [210, 252, 310, 720]) {
      await page.evaluate((height) => {
        const visual = window.visualViewport
        Object.defineProperty(visual, 'height', { value: height, configurable: true })
        visual.dispatchEvent(new Event('resize'))
      }, height)
      await page.waitForFunction((h) => document.querySelector('.workspace').offsetHeight === h, height)
      await page.waitForFunction(
        () => {
          const input = document.querySelector('.composer textarea')
          return input.scrollHeight - input.scrollTop - input.clientHeight <= 2
        },
        undefined,
        { timeout: 2000 },
      )
      const rects = await page.evaluate(() =>
        [
          '.chat-header',
          '.composer .attachment-preview',
          '.composer textarea',
          '.composer .send',
          '.status-strip',
        ].map((selector) => {
          const el = document.querySelector(selector)
          const { top, bottom, height } = el.getBoundingClientRect()
          return [top, bottom, height]
        }),
      )
      const [header, preview, editor, send, status] = rects
      assert.equal(status[2] === 0, height < 720, 'restore the strip on small viewport changes')
      assert.ok(
        header[1] <= preview[0] + 1 &&
          preview[1] <= editor[0] + 1 &&
          editor[2] >= 34 &&
          editor[1] <= send[0] + 1 &&
          send[2] > 0 &&
          send[1] <= (status[2] ? status[0] : height) + 1 &&
          status[1] <= height + 1,
        JSON.stringify(rects),
      )
      assert.equal(await input.inputValue(), draft)
    }
    await page.locator('.composer .attachment-controls').getByText('移除').click()
    assert.equal(await input.inputValue(), draft)
    assert.equal(commandWrites.length, 0)
  },
  { hasTouch: true, viewport: { width: 375, height: 812 } },
)
console.log('PASS keyboard-height attachment preview, text and send visibility: ' + engine)

await withWorkspaceFixture(
  async (ctx) => {
    const { page, sessionRow, commandWrites } = ctx
    ctx.updateAttention(false, undefined, false)
    await page.addInitScript(() => Object.defineProperty(navigator, 'userAgent', { value: 'iPhone' }))
    await loginWorkspace(ctx)
    await sessionRow('项目 A').locator('.thread-row').click()
    const input = page.getByLabel('会话消息输入')
    assert.equal(await input.getAttribute('enterkeyhint'), 'send')
    await input.fill('第一行第二行')
    const blank = page.getByRole('region', { name: '会话消息', exact: true })
    const reply = blank.locator('.message.agent .bubble p').last()
    await blank.locator('.message.agent .copy-message').last().tap()
    assert.equal(await input.isVisible(), true)
    await reply.tap()
    await input.waitFor({ state: 'hidden', timeout: 3000 })
    const header = page.locator('.chat-header')
    assert.equal(await header.isVisible(), false)
    assert.equal((await blank.boundingBox()).y, 0)
    await reply.tap()
    await input.waitFor({ timeout: 3000 })
    assert.equal(await header.isVisible(), true)
    const tapMargin = () => blank.tap({ position: { x: 2, y: 30 } })
    await tapMargin()
    await input.waitFor({ state: 'hidden' })
    await tapMargin()
    await input.waitFor()
    assert.equal(await input.inputValue(), '第一行第二行')
    await input.focus()
    await page.locator('button.send:enabled').waitFor()
    await input.evaluate((el) => el.setSelectionRange(3, 3))
    await page.keyboard.insertText('\n')
    assert.equal(await input.inputValue(), '第一行\n第二行')
    assert.equal(await input.evaluate((el) => document.activeElement === el), true)
    assert.equal(commandWrites.length, 0)
    for (const mode of ['selected', 'delete', 'replace', 'paired']) {
      await input.fill('123')
      await input.evaluate((el, mode) => {
        const change = (inputType, text, start, end) => {
          const options = { bubbles: true, inputType, data: text || null }
          el.dispatchEvent(new InputEvent('beforeinput', options))
          el.setRangeText(text, start, end, 'end')
          el.dispatchEvent(new InputEvent('input', options))
        }
        el.setSelectionRange(mode === 'selected' ? 2 : 3, 3)
        if (mode === 'paired' || mode === 'delete') change('deleteContentBackward', '', 2, 3)
        if (mode !== 'delete') change('insertLineBreak', '\n', 2, mode === 'paired' ? 2 : 3)
      }, mode)
      if (mode === 'delete') {
        assert.equal(await input.inputValue(), '12')
        await page.waitForTimeout(80)
        await page.keyboard.insertText('\n')
      }
      const expected = ['selected', 'delete'].includes(mode) ? '12\n' : '123\n'
      assert.equal(await input.inputValue(), expected, mode)
      assert.equal(await input.evaluate((el) => el.selectionStart), expected.length)
    }
    assert.equal(commandWrites.length, 0)
    await page.keyboard.insertText('456')
    const sent = page.waitForRequest('**/targets/east/threads/shared/messages')
    await input.press('Enter')
    assert.equal((await sent).postDataJSON().text, '123\n456')
  },
  { hasTouch: true, viewport: { width: 375, height: 812 } },
)
console.log('PASS mobile send hint, direct newline insertion and Enter submission: ' + engine)
