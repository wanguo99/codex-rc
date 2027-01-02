import { test, assert, button, component, field, mount, patch } from './harness.mjs'
import { tick } from './workbench.mjs'

async function composer(t) {
  const p = await component(t)
  await p.evaluate(async () => {
    document.getElementById('app').classList.add('composer')
    window.edits = []
    await window.mount(
      'ComposerInput.vue',
      {
        modelValue: '原稿',
        templates: [],
        inputHistory: [],
        placeholder: '输入消息',
        disabled: false,
        canPasteFiles: true,
        canSendTemplate: true,
        'onUpdate:modelValue': (v) => {
          window.edits.push(v)
          window.props.modelValue = v
        },
      },
      {},
      ['pasteFiles', 'sendTemplate'],
    )
  })
  return p
}

for (const action of ['粘贴文字、图片或文件', '剪切全部']) {
  for (const guard of ['disabled', 'libraryOnly']) {
    test(`clipboard ${action} drops a pending result on ${guard}`, async (t) => {
      const p = await composer(t)
      await p.evaluate(() => {
        Object.defineProperty(navigator, 'clipboard', {
          configurable: true,
          value: {
            readText: () => new Promise((resolve) => (window.finish = () => resolve('旧剪贴板'))),
            writeText: (v) => new Promise((resolve) => (window.finish = () => resolve(v))),
          },
        })
        window.oldInput = document.querySelector('.composer-editor textarea')
      })
      await button(p, action).click()
      await patch(p, { [guard]: true })
      await tick(p)
      const state = await p.evaluate(() => [
        window.oldInput.isConnected,
        window.oldInput.disabled,
        typeof window.finish,
      ])
      assert.deepEqual(state, guard === 'libraryOnly' ? [false, false, 'function'] : [true, true, 'function'])
      await p.evaluate(() => window.finish())
      await tick(p)
      await patch(p, { [guard]: false })
      await tick(p)
      // CHECK auto-clipboard-guards
      assert.deepEqual(await p.evaluate(() => [window.edits, window.calls]), [[], []])
      assert.equal(await field(p, '会话消息输入').inputValue(), '原稿')
      assert.equal(await p.locator('.paste-note').count(), 0)
      assert.ok(await button(p, action).isEnabled())
    })
  }
}

for (const textFallback of [true, false]) {
  test(`rich clipboard drops partial files after getType failure with fallback ${textFallback}`, async (t) => {
    const p = await composer(t)
    const editor = field(p, '会话消息输入')
    await editor.evaluate((el, support) => {
      el.setSelectionRange(1, 1)
      window.steps = []
      Object.defineProperty(navigator, 'clipboard', {
        configurable: true,
        value: {
          read: async () => [
            {
              types: ['image/png'],
              getType: async (type) => {
                window.steps.push(type)
                return new Blob(['fixture'], { type })
              },
            },
            {
              types: ['image/jpeg'],
              getType: async (type) => {
                window.steps.push(type)
                throw new Error('fixture')
              },
            },
          ],
          readText: async () => {
            window.steps.push('text')
            if (!support) throw new Error('fixture')
            return '替代文本'
          },
        },
      })
    }, textFallback)
    await button(p, '粘贴文字、图片或文件').click()
    await tick(p)
    // CHECK auto-clipboard-partial
    assert.deepEqual(await p.evaluate(() => window.steps), ['image/png', 'image/jpeg', 'text'])
    assert.deepEqual(await p.evaluate(() => window.calls), [])
    assert.equal(await editor.inputValue(), textFallback ? '原替代文本稿' : '原稿')
    assert.equal(await p.getByText(/浏览器限制剪贴板读取/).count(), textFallback ? 0 : 1)
  })
}

for (const timing of ['pending', 'after-feedback']) {
  test(`markdown delegated copy and node removal ${timing}`, async (t) => {
    const p = await component(t)
    const code = (value) => ({ text: ['~~~js', `const item = ${value}`, '~~~'].join('\n') })
    await mount(p, 'MessageContent.vue', code(1))
    const copy = p.locator('button[data-copy-code]')
    const original = await copy.evaluate((el) => {
      window.copiedElement = el
      window.feedback = []
      const timer = window.setTimeout.bind(window)
      window.setTimeout = (fn, delay, ...rest) =>
        delay === 1600 ? window.feedback.push(fn) : timer(fn, delay, ...rest)
      Object.defineProperty(navigator, 'clipboard', {
        configurable: true,
        value: {
          writeText: (value) =>
            new Promise((resolve) => {
              window.copiedValue = value
              window.finish = resolve
            }),
        },
      })
      return [el.textContent, el.getAttribute('aria-label')]
    })
    await copy.click()
    assert.match(await p.evaluate(() => window.copiedValue), /const item = 1/)
    if (timing === 'after-feedback') {
      await p.evaluate(() => window.finish())
      await tick(p)
      assert.equal(await copy.textContent(), '已复制')
    }
    await patch(p, { text: '换成纯文字' })
    await tick(p)
    assert.equal(await copy.count(), 0)
    if (timing === 'pending') await p.evaluate(() => window.finish())
    await tick(p)
    const oldState = () =>
      p.evaluate(() => {
        const el = window.copiedElement
        return [el.isConnected, el.textContent, el.getAttribute('aria-label')]
      })
    // CHECK auto-clipboard-detached
    assert.equal(await p.evaluate(() => window.feedback.length), timing === 'pending' ? 0 : 1)
    if (timing === 'pending') assert.deepEqual(await oldState(), [false, ...original])
    else assert.deepEqual(await oldState(), [false, '已复制', '已' + original[1]])
    await patch(p, code(2))
    await copy.waitFor()
    await p.evaluate(() => window.feedback.forEach((fn) => fn()))
    // CHECK auto-clipboard-old-timer
    assert.deepEqual(await oldState(), [false, ...original])
    assert.deepEqual(await copy.evaluate((el) => [el.textContent, el.getAttribute('aria-label')]), original)
  })
}
