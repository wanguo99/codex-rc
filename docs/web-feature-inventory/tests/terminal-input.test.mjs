import { assert, button, test } from './harness.mjs'
import { phone, tick, gone } from './workbench.mjs'
import { terminal, openReady, systemPaste, ready } from './terminal-fixture.mjs'

const waitText = async (ctx, expected) => {
  const timeout = AbortSignal.timeout(3500)
  while (!timeout.aborted && ctx.text() !== expected) await tick(ctx.p)
  assert.equal(ctx.text(), expected)
}

test('手机辅助键、下一键修饰、原生键盘键及取消修饰', () =>
  terminal(async (ctx) => {
    const { panel, p } = ctx
    await openReady(ctx)
    const keyboard = panel.getByLabel('终端输入')
    await button(panel, '系统键盘').tap()
    const keys = {
      Enter: '\r',
      Backspace: '\x7f',
      Escape: '\x1b',
      Tab: '\t',
      ArrowUp: '\x1b[A',
      ArrowRight: '\x1b[C',
      ArrowDown: '\x1b[B',
      ArrowLeft: '\x1b[D',
    }
    let expected = ''
    for (const [key, value] of Object.entries(keys)) {
      if (!(await panel.locator('.native-input:focus').count())) await button(panel, '系统键盘').tap()
      await p.keyboard.press(key)
      // CHECK term-native-key
      await waitText(ctx, (expected += value))
    }
    if (!(await panel.locator('.native-input:focus').count())) await button(panel, '系统键盘').tap()
    await p.keyboard.press('Control+D')
    // CHECK term-ctrl-key
    await waitText(ctx, (expected += '\x04'))
    await button(panel, '更多按键').tap()
    for (const [key, value] of Object.entries({
      Tab: '\t',
      Esc: '\x1b',
      '↑': '\x1b[A',
      '↓': '\x1b[B',
      '←': '\x1b[D',
      '→': '\x1b[C',
      'Ctrl+C': '\x03',
      回车: '\r',
    })) {
      await button(panel, key).tap()
      // CHECK term-aux-key
      await waitText(ctx, (expected += value))
    }
    for (const [key, suffix] of [
      ['Alt', '\x1bq'],
      ['Ctrl', '\x11'],
    ]) {
      if (!(await panel.locator('.native-input:focus').count())) {
        await button(panel, '系统键盘').tap()
        await button(panel, '更多按键').tap()
      }
      const b = button(panel, key)
      await b.tap()
      assert.equal(await b.getAttribute('aria-pressed'), 'true')
      await p.keyboard.insertText('q')
      // CHECK term-modifier
      await waitText(ctx, (expected += suffix))
      assert.equal(await b.getAttribute('aria-pressed'), 'false')
      await b.tap()
      await b.tap()
      // CHECK term-cancel-modifier
      assert.equal(await b.getAttribute('aria-pressed'), 'false')
      await b.tap()
      await p.evaluate(() => window.dispatchEvent(new Event('blur')))
      assert.equal(await b.getAttribute('aria-pressed'), 'false')
      await b.tap()
      await keyboard.blur()
      assert.equal(await b.count(), 0)
      assert.equal(await panel.locator('.terminal-keyboard.read').count(), 1)
    }
  }, phone))

test('手机 beforeinput 删除与回车，候选期间忽略、失焦清空，粘贴与拖入只消费一次', () =>
  terminal(async (ctx) => {
    const { panel } = ctx
    await openReady(ctx)
    const k = panel.getByLabel('终端输入')
    let expected = ''
    const before = async (inputType, data = null, cancelable = true) => {
      if (!(await panel.locator('.native-input:focus').count())) await button(panel, '系统键盘').tap()
      return k.evaluate(
        (el, params) => el.dispatchEvent(new InputEvent('beforeinput', { ...params, bubbles: true })),
        { inputType, data, cancelable },
      )
    }
    for (const [kind, character] of Object.entries({
      deleteContentBackward: '\x7f',
      deleteContentForward: '\x1b[3~',
      insertLineBreak: '\r',
      insertParagraph: '\r',
    })) {
      // CHECK term-before-key
      assert.equal(await before(kind), false)
      await waitText(ctx, (expected += character))
    }
    for (const type of ['insertFromPaste', 'insertFromDrop']) {
      // CHECK term-before-paste
      assert.equal(await before(type, 'synthetic'), false)
      await waitText(ctx, (expected += 'synthetic'))
      assert.equal(await before(type, 'next', false), true)
      await k.fill('next')
      await waitText(ctx, (expected += 'next'))
    }
    await k.evaluate((el) => {
      el.dispatchEvent(new CompositionEvent('compositionstart', { bubbles: true }))
      el.value = 'draft'
      for (const key of ['Enter', 'Tab', 'Backspace'])
        el.dispatchEvent(new KeyboardEvent('keydown', { key, bubbles: true, isComposing: true }))
      el.dispatchEvent(
        new InputEvent('beforeinput', {
          inputType: 'deleteContentForward',
          cancelable: true,
          isComposing: true,
          bubbles: true,
        }),
      )
      el.blur()
      el.dispatchEvent(new CompositionEvent('compositionend', { bubbles: true }))
    })
    await tick(ctx.p)
    // CHECK term-abort-ime
    assert.deepEqual([await k.inputValue(), ctx.text()], ['', expected])
    await button(panel, '系统键盘').tap()
    await k.fill('two\nlines')
    // CHECK term-typed-paste
    await panel.getByRole('dialog', { name: '确认粘贴' }).waitFor()
    assert.equal(ctx.text(), expected)
  }, phone))

test('手机滑动、结束触碰、touchcancel 和多指都取消长按选字，点击不冲掉已有选区', () =>
  terminal(async (ctx) => {
    const { panel, last, p } = ctx
    await openReady(ctx)
    last().send(Buffer.from('demo word pair'))
    const line = panel.locator('.xterm-rows > div').filter({ hasText: 'demo word' }).first()
    await line.waitFor()
    const setup = async (type) =>
      line.evaluate((row, type) => {
        const box = row.getBoundingClientRect()
        const pt = { clientX: box.left + 18, clientY: box.top + box.height / 2 }
        const emit = (kind, count = 1) => {
          const e = new Event(kind, { bubbles: true })
          Object.defineProperty(e, 'touches', { value: Array(count).fill(pt) })
          row.dispatchEvent(e)
        }
        emit('touchstart', type === 'multi' ? 2 : 1)
        if (type !== 'multi') emit(type)
      }, type)
    for (const kind of ['touchmove', 'touchend', 'touchcancel', 'multi']) {
      await setup(kind)
      await p.waitForTimeout(700)
      // CHECK term-hold-cancel
      assert.equal(await p.evaluate(() => getSelection().toString()), '')
    }
    await line.evaluate((row) => {
      const range = document.createRange()
      range.selectNodeContents(row)
      const sel = getSelection()
      sel.removeAllRanges()
      sel.addRange(range)
      row.click()
    })
    // CHECK term-preserve
    assert.equal(await panel.locator('.native-input:focus').count(), 0)
  }, phone))

test('桌面拖动边界、尺寸重算和最大化互斥，页面离开释放输入', () =>
  terminal(async (ctx) => {
    const { panel, p, messages } = ctx
    await openReady(ctx)
    const drag = async () => {
      const rect = await panel.locator('header strong').boundingBox()
      await p.mouse.move(rect.x + 5, rect.y + 3)
      await p.mouse.down()
      await p.mouse.move(1, 1, { steps: 4 })
      await p.mouse.up()
      await tick(p)
    }
    await drag()
    const { x, y } = await panel.boundingBox()
    // CHECK term-drag
    assert.ok(x >= 0 && x <= 2 && y >= 0 && y <= 2)
    await button(panel, '最大化终端').click()
    const before = await panel.boundingBox()
    await drag()
    assert.deepEqual(await panel.boundingBox(), before)
    await button(panel, '还原终端').click()
    await p.setViewportSize({ width: 840, height: 600 })
    await tick(p)
    const after = await panel.boundingBox()
    // CHECK term-clamp
    assert.ok(after.x >= 0 && after.y >= 0 && after.x + after.width <= 841 && after.y + after.height <= 601)
    await p.evaluate(() => window.dispatchEvent(new PageTransitionEvent('pagehide')))
    await gone(panel)
    // CHECK term-leave
    assert.equal(messages.filter((v) => v.type === 'close').length, 1)
  }))

test('未就绪二进制输出与超大缓冲均报告容量错误，不显示内容', () =>
  terminal(
    async (ctx) => {
      const { header, panel, binary } = ctx
      for (let i = 0; i < 2; i++) {
        await header.click()
        // CHECK term-backpressure
        await panel.getByText(/终端连接数或请求频率已达上限/).waitFor()
        assert.equal(binary.length, 0)
        await button(panel, '关闭').click()
      }
    },
    {},
    (ws, frame, rig) => {
      if (frame.type !== 'open') return
      if (rig.sockets.length === 1) ws.send(Buffer.from('not-yet-ready'))
      else {
        ready(ws)
        ws.send(Buffer.alloc(1048577))
      }
    },
  ))

test('系统粘贴长文本按字节分片，超过粘贴限制不传输', () =>
  terminal(async (ctx) => {
    const { panel, p, binary, text } = ctx
    await openReady(ctx)
    const field = panel.locator('.xterm-helper-textarea')
    await systemPaste(field, '字'.repeat(30000))
    const timeout = AbortSignal.timeout(5000)
    while (!timeout.aborted && text().length < 30000) await tick(p)
    // CHECK term-chunk
    assert.deepEqual(
      binary.map((b) => b.length),
      [32768, 32768, 24464],
    )
    await systemPaste(field, 'x'.repeat(262145))
    await panel.getByText('粘贴内容过长，请分段粘贴。').waitFor()
    // CHECK term-limit
    assert.equal(text().length, 30000)
  }))
