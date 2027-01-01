import { test, assert, active, button, component, field } from './harness.mjs'
import { workbench, tick, phone } from './workbench.mjs'

async function editor(t, options = {}) {
  const p = await component(t, options)
  await p.evaluate(async () => {
    document.getElementById('app').classList.add('composer')
    await window.mount('ComposerInput.vue', {
      modelValue: '',
      templates: [],
      inputHistory: ['有历史'],
      placeholder: '输入消息',
      disabled: false,
      canPasteFiles: true,
      canSendTemplate: true,
      'onUpdate:modelValue': (v) => (window.props.modelValue = v),
      onKeydown: (e) => window.calls.push(e.key),
    })
  })
  return {
    p,
    input: field(p, '会话消息输入'),
    paste: button(p, '粘贴文字、图片或文件'),
    cut: button(p, '剪切全部'),
  }
}

test('keyboard newline, IME composition, visual count and readonly whitespace', () =>
  workbench(async ({ page: p, input, open, commandWrites }) => {
    await open()
    await input.fill('  ')
    await p.getByText('请输入非空内容。', { exact: true }).waitFor()
    // CHECK edit-invalid
    assert.equal(await input.getAttribute('aria-invalid'), 'true')
    assert.equal(await input.getAttribute('placeholder'), 'Enter 发送 · Shift+Enter 换行')
    assert.equal(await input.getAttribute('enterkeyhint'), 'send')
    await input.dispatchEvent('compositionstart')
    // CHECK edit-ime
    assert.equal(await input.getAttribute('data-composing'), 'true')
    assert.equal(await input.getAttribute('aria-invalid'), 'false')
    assert.equal(await p.getByText('请输入非空内容。', { exact: true }).count(), 0)
    await input.dispatchEvent('compositionend')
    await input.fill('  字😀')
    await input.press('Shift+Enter')
    await p.keyboard.insertText('b  ')
    // CHECK edit-multiline
    assert.equal(await input.inputValue(), '  字😀\nb  ')
    assert.equal(await p.locator('.composer .draft-count').innerText(), '4 字')
    await input.fill('')
    assert.equal(await p.locator('.composer .draft-count').count(), 0)
    assert.equal(commandWrites.length, 0)
  }))

test('IME states, code 229, propagation and modified arrow selection', async (t) => {
  const { p, input } = await editor(t)
  await input.fill('正在编辑')
  const states = await input.evaluate((el) => {
    const bubbled = []
    document.addEventListener('keydown', (e) => bubbled.push(e.key))
    const keys = (opts = {}) => {
      for (const key of ['Escape', 'Enter', 'ArrowUp']) {
        const e = new KeyboardEvent('keydown', { key, bubbles: true, cancelable: true, ...opts })
        el.dispatchEvent(e)
      }
    }
    el.dispatchEvent(new CompositionEvent('compositionstart', { bubbles: true }))
    keys()
    el.dispatchEvent(new CompositionEvent('compositionend', { bubbles: true }))
    keys({ isComposing: true })
    keys({ keyCode: 229 })
    return [bubbled, window.calls.slice()]
  })
  // CHECK edit-compose-escape
  assert.deepEqual(states, [['Enter', 'ArrowUp', 'Enter', 'ArrowUp', 'Enter', 'ArrowUp'], []])
  for (const modifier of ['shiftKey', 'metaKey', 'altKey', 'ctrlKey', null]) {
    const initial = await input.inputValue()
    const clean = await input.evaluate((el, modifier) => {
      el.setSelectionRange(0, modifier ? 0 : el.value.length)
      const e = new KeyboardEvent('keydown', {
        key: 'ArrowUp',
        bubbles: true,
        cancelable: true,
        ...(modifier ? { [modifier]: true } : {}),
      })
      return el.dispatchEvent(e)
    }, modifier)
    // CHECK edit-modifier
    assert.ok(clean)
    assert.equal(await input.inputValue(), initial)
  }
  assert.deepEqual(await p.evaluate(() => window.calls), Array(5).fill('ArrowUp'))
})

test('iOS keyboard replacement detection respects surrogate pairs, selection and cancelled edits', async (t) => {
  const { input } = await editor(t, { ...phone, userAgent: 'Mozilla/5.0 (iPad; CPU OS 17_0 like Mac OS X)' })
  const repair = async (text, removed, kind, mode = '') =>
    input.evaluate(
      (el, { text, removed, kind, mode }) => {
        el.value = text
        const end = text.length
        el.setSelectionRange(mode === 'selected' ? end - removed : end, end)
        const opts = { inputType: kind, data: '\n', bubbles: true, isComposing: mode === 'ime' }
        el.dispatchEvent(new InputEvent('beforeinput', opts))
        if (mode === 'blur') el.dispatchEvent(new FocusEvent('blur'))
        el.setRangeText('\n', end - removed, end, 'end')
        el.dispatchEvent(new InputEvent('input', opts))
        return [el.value, el.selectionStart]
      },
      { text, removed, kind, mode },
    )
  for (const kind of ['insertLineBreak', 'insertParagraph', 'insertText']) {
    // CHECK edit-ios
    assert.deepEqual(await repair('x😀', 2, kind), ['x😀\n', 4])
    assert.deepEqual(await repair('x字', 1, kind), ['x字\n', 3])
  }
  for (const reason of ['selected', 'blur', 'ime']) {
    // CHECK edit-ios-bypass
    assert.deepEqual(await repair('xy', 1, 'insertLineBreak', reason), ['x\n', 2])
  }
  // CHECK edit-ios-width
  assert.deepEqual(await repair('xyz', 2, 'insertLineBreak'), ['x\n', 2])
  assert.deepEqual(await repair('xy😀', 3, 'insertLineBreak'), ['x\n', 2])
})

test('automatic sizing, font and viewport events, caret scrolling and teardown', async (t) => {
  const { p, input } = await editor(t)
  const probe = p.locator('body > textarea[aria-hidden=true]')
  await input.fill('行\n'.repeat(16))
  await tick(p)
  // CHECK edit-ruler
  assert.equal(await input.evaluate((el) => el.style.height), '160px')
  assert.equal(await probe.inputValue(), '')
  assert.equal(await probe.getAttribute('tabindex'), '-1')
  for (const event of ['font', 'window']) {
    await input.evaluate((el, event) => {
      el.style.height = '54px'
      if (event === 'font') document.fonts.dispatchEvent(new Event('loadingdone'))
      else window.dispatchEvent(new Event('resize'))
    }, event)
    await tick(p)
    // CHECK edit-reflow
    assert.equal(await input.evaluate((el) => el.style.height), '160px')
  }
  await input.focus()
  await input.evaluate((el) => {
    el.setSelectionRange(el.value.length, el.value.length)
    el.scrollTop = 0
    el.style.maxHeight = '55px'
  })
  await tick(p)
  // CHECK edit-caret
  assert.ok(
    await input.evaluate((el) => el.scrollTop > 0 && el.scrollTop + el.clientHeight >= el.scrollHeight - 1),
  )
  await input.fill('短句')
  await tick(p)
  assert.ok(
    await input.evaluate((el) => parseFloat(el.style.height) >= 34 && parseFloat(el.style.height) < 55),
  )
  await p.evaluate(() => window.mountedApp.unmount())
  // CHECK edit-cleanup
  assert.equal(await probe.count(), 0)
})

test('clipboard button pastes text only at saved selection and normalizes CR line endings', async (t) => {
  const { p, input, paste, cut } = await editor(t)
  assert.ok(await cut.isDisabled())
  await p.evaluate(() => {
    window.reads = 0
    Object.defineProperty(navigator, 'clipboard', {
      configurable: true,
      value: {
        read: async () => {
          window.reads++
          return [
            { types: ['text/plain'], getType: async () => new Blob(['甲\r\n乙\r']) },
            { types: ['text/plain'], getType: async () => new Blob(['不应选取']) },
          ]
        },
        writeText: async (s) => (window.copied = s),
      },
    })
  })
  await input.fill('AxxD')
  assert.equal(await p.evaluate(() => window.reads), 0)
  await input.evaluate((el) => el.setSelectionRange(1, 3, 'backward'))
  await paste.click()
  await active(input)
  // CHECK edit-paste-text
  assert.equal(await input.inputValue(), 'A甲\n乙\nD')
  assert.deepEqual(await input.evaluate((el) => [el.selectionStart, el.selectionEnd]), [5, 5])
  await input.evaluate((el) => el.setSelectionRange(1, 2))
  await cut.click()
  await p.getByText('已剪切全部文字。').waitFor()
  // CHECK edit-cut
  assert.equal(await p.evaluate(() => window.copied), 'A甲\n乙\nD')
  assert.equal(await input.inputValue(), '')
  await active(input)
  await input.fill('新内容')
  assert.equal(await p.getByText('已剪切全部文字。').count(), 0)
})

test('clipboard pending blocks other clipboard buttons and a changed draft never gets replaced', async (t) => {
  const { p, input, paste, cut } = await editor(t)
  await p.evaluate(() =>
    Object.defineProperty(navigator, 'clipboard', {
      configurable: true,
      value: {
        readText: () => new Promise((resolve) => (window.settle = () => resolve('旧剪贴板'))),
        writeText: (text) =>
          new Promise(
            (resolve) =>
              (window.settle = () => {
                window.copied = text
                resolve()
              }),
          ),
      },
    }),
  )
  await input.fill('旧内容')
  for (const op of ['paste', 'cut']) {
    const control = op === 'paste' ? paste : cut
    await control.click()
    // CHECK edit-clip-lock
    assert.equal(await control.getAttribute('aria-busy'), 'true')
    assert.ok((await paste.isDisabled()) && (await cut.isDisabled()))
    await input.fill(op + ' 新内容')
    await p.evaluate(() => window.settle())
    const msg = op === 'paste' ? '草稿已变化，请再次点击粘贴。' : '已复制原草稿，当前草稿已变化，未清空。'
    await p.getByText(msg).waitFor()
    // CHECK edit-clip-changed
    assert.equal(await input.inputValue(), op + ' 新内容')
  }
  assert.equal(await p.evaluate(() => window.copied), 'paste 新内容')
})

test('empty, rejected and oversized clipboard preserve draft, manual native paste stays available', async (t) => {
  const { p, input, paste, cut } = await editor(t)
  await input.fill('ab')
  await p.evaluate(async () => {
    const { configureLimits } = await import('/src/domain/composer.ts')
    configureLimits({ messageChars: 4 })
    const blocked = async () => {
      throw new Error('fixture')
    }
    window.raw = ''
    Object.defineProperty(navigator, 'clipboard', {
      configurable: true,
      value: {
        read: blocked,
        readText: async () => window.raw,
        writeText: blocked,
      },
    })
    window.exec = false
    document.execCommand = (action) => action === 'copy' && window.exec
  })
  await paste.click()
  // CHECK edit-paste-empty
  await p.getByText('剪贴板中没有可粘贴的内容。').waitFor()
  await p.evaluate(() => (window.raw = '😀😀😀'))
  await paste.click()
  // CHECK edit-paste-limit
  await p.getByText(/粘贴后超过单条消息 4 字限制，超出 1 字/).waitFor()
  assert.equal(await input.inputValue(), 'ab')
  await p.evaluate(() => (window.raw = '😀😀'))
  await paste.click()
  await active(input)
  // CHECK edit-paste-fallback
  assert.equal(await input.inputValue(), 'ab😀😀')
  await p.evaluate(() => delete navigator.clipboard.readText)
  await paste.click()
  // CHECK edit-paste-denied
  await p.getByText(/浏览器限制剪贴板读取/).waitFor()
  await active(input)
  const native = await input.evaluate((el) => {
    const data = new DataTransfer()
    data.setData('text/plain', '示例')
    const event = new ClipboardEvent('paste', { clipboardData: data, cancelable: true, bubbles: true })
    return el.dispatchEvent(event)
  })
  // CHECK edit-native
  assert.ok(native)
  await cut.click()
  await p.getByText('浏览器限制剪贴板写入，原草稿已保留。').waitFor()
  // CHECK edit-cut-denied
  assert.equal(await input.inputValue(), 'ab😀😀')
  await p.evaluate(() => (window.exec = true))
  await cut.click()
  await p.getByText('已剪切全部文字。').waitFor()
  // CHECK edit-cut-fallback
  assert.equal(await input.inputValue(), '')
})

test('limits accept only smaller positive integers and count trimmed Unicode points', async (t) => {
  const p = await component(t)
  const data = await p.evaluate(async () => {
    const { limits, configureLimits, composerText } = await import('/src/domain/composer.ts')
    configureLimits(null)
    configureLimits({
      messageChars: '4',
      fileCount: -1,
      projectFileBytes: 0,
      imageCount: 1.5,
      imageSourceBytes: 30000000,
      textFileBytes: 22,
    })
    const after = { ...limits }
    configureLimits({ messageChars: 2, textFileBytes: 24 })
    return [
      after,
      limits.textFileBytes,
      composerText(' 😀中 ‘ ').excess,
      composerText(' \n ', 'image').valid,
      composerText(' \n ').valid,
    ]
  })
  // CHECK edit-limits
  assert.deepEqual(data, [
    {
      messageChars: 64000,
      imageCount: 10,
      imageSourceBytes: 20000000,
      fileCount: 10,
      textFileBytes: 22,
      projectFileBytes: 1073741824,
    },
    22,
    2,
    true,
    false,
  ])
})

test('composer tool container thresholds independently follow available space', async (t) => {
  const { p, input } = await editor(t)
  await input.fill('计数')
  const widths = []
  for (const n of [381, 380, 330, 280]) {
    widths.push(
      await p.locator('.composer-input').evaluate((box, n) => {
        box.style.boxSizing = 'content-box'
        box.style.width = n + 'px'
        const style = (selector) => getComputedStyle(box.querySelector(selector))
        return [
          style('.composer-bottom').gap,
          style('.composer-bottom').flexWrap,
          style('.draft-count').display === 'none',
          style('.composer-mark').display === 'none',
        ]
      }, n),
    )
  }
  // CHECK edit-compact
  assert.deepEqual(widths, [
    ['4px', 'nowrap', false, false],
    ['3px', 'nowrap', true, false],
    ['2px', 'nowrap', true, false],
    ['2px', 'wrap', true, true],
  ])
})

test('pending attention and mute adapt the hint, preserving an editable draft', () =>
  workbench(async ({ page: p, input, open, sessionRow, controls, commandWrites }) => {
    controls.controlStatusOverride = { canSend: false, needsAttention: true, blockingAttention: true }
    await open('项目 B')
    await input.fill('先写一部分')
    await p.waitForFunction(
      () =>
        document.querySelector('.composer-editor textarea')?.placeholder ===
        '等待交互后发送 · Shift+Enter 换行',
    )
    // CHECK edit-blocked
    assert.ok(await input.isEnabled())
    await button(p, '常用提示词').click()
    const panel = p.getByRole('dialog', { name: '常用提示词' })
    await panel.getByText('当前会话暂不可发送。').waitFor()
    assert.equal(await panel.locator('.template-choice').first().getAttribute('aria-disabled'), 'true')
    await button(panel, '关闭常用提示词').click()
    const row = sessionRow('项目 B')
    await row.locator('.row-more').click()
    await button(row, '勿扰').click()
    await p.waitForFunction(
      () =>
        document.querySelector('.composer-editor textarea')?.placeholder === '暂不可发送 · Shift+Enter 换行',
    )
    // CHECK edit-muted
    assert.equal(await input.inputValue(), '先写一部分')
    assert.equal(commandWrites.length, 0)
  }))

test('detached editor ignores delayed clipboard events after the session changes', async (t) => {
  for (const kind of ['paste', 'cut']) {
    const { p, input, paste, cut } = await editor(t)
    await input.fill('独立草稿')
    await p.evaluate(() =>
      Object.defineProperty(navigator, 'clipboard', {
        configurable: true,
        value: {
          readText: () => new Promise((resolve) => (window.done = () => resolve('旧剪贴板'))),
          writeText: () => new Promise((resolve) => (window.done = () => resolve())),
        },
      }),
    )
    await (kind === 'paste' ? paste : cut).click()
    await p.evaluate(() => {
      window.mountedApp.unmount()
      window.done()
    })
    await tick(p)
    // CHECK edit-clip-retire
    assert.equal(await p.evaluate(() => window.props.modelValue), '独立草稿')
  }
})

test('unexpected copy failure leaves the editor text intact', async (t) => {
  const { p, input, cut } = await editor(t)
  await input.fill('合成文本')
  await p.evaluate(() => {
    Object.defineProperty(navigator, 'clipboard', {
      configurable: true,
      value: {
        writeText: async () => {
          throw new Error('fixture')
        },
      },
    })
    const native = document.createElement.bind(document)
    document.createElement = (tag, ...args) => {
      if (tag === 'textarea') throw new Error('fixture')
      return native(tag, ...args)
    }
  })
  await cut.click()
  await p.getByText('剪切失败，原草稿已保留。').waitFor()
  // CHECK edit-cut-catch
  assert.equal(await input.inputValue(), '合成文本')
})
