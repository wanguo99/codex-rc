import { assert, button, component, mount, patch, test } from '../harness.mjs'
import { phone, tick } from '../workbench.mjs'

// Set only the table's two measured widths. Formula loading and slot rendering
// still use the application's actual Markdown and KaTeX implementations.
test('表格恰好多一个像素、列数边界及公式二次测量，移除和卸载均停止监听', async (t) => {
  const p = await component(t)
  await p.evaluate(() => {
    window.observers = []
    window.ResizeObserver = class {
      constructor(fn) {
        this.fn = fn
        this.exited = 0
      }
      observe(root) {
        if (!root.matches('.markdown-body')) return
        window.observers.push(this)
        const scroller = root.querySelector('.table-scroll')
        this.view = 144
        this.content = 145
        Object.defineProperties(scroller, {
          clientWidth: { get: () => this.view },
          scrollWidth: { get: () => this.content + Number(!!root.querySelector('[data-rendered=true]')) },
        })
      }
      disconnect() {
        this.exited++
      }
    }
  })
  const table = '|甲|乙|\n|---|---|\n|一|二|'
  const wide = p.locator('.table-wrap.wide-table')
  await mount(p, 'MessageContent.vue', { text: table })
  // CHECK path-mid-table-exact
  assert.equal(await wide.count(), 0)
  assert.equal(await p.locator('thead th').count(), 2)
  const cases = await p.evaluate(() => {
    const ob = observers[0]
    return [
      [144, 146],
      [144, 145],
      [143, 143],
      [144, 144],
    ].map(([view, content]) => {
      Object.assign(ob, { view, content })
      ob.fn()
      return document.querySelector('.table-wrap').classList.contains('wide-table')
    })
  })
  // CHECK path-mid-table-resize
  assert.deepEqual(cases, [true, false, true, false])
  await patch(p, { text: '无表格' })
  assert.equal(await p.evaluate(() => observers[0].exited), 1)
  await patch(p, { text: table.replace('一', '$x$') })
  await p.locator('.table-wrap [data-rendered=true]').waitFor()
  // CHECK path-mid-table-math
  assert.equal(await wide.count(), 1)
  assert.ok(await button(p, '阅读表格').isVisible())
  await p.evaluate(() => window.mountedApp.unmount())
  assert.deepEqual(await p.evaluate(() => observers.map((ob) => ob.exited)), [1, 1])
})

test('表格阅读区跨界、非主指针和取消手势均保持打开，Esc 不冒泡，原入口已移除时不抢焦点', async (t) => {
  const p = await component(t, phone)
  const row = (v) => '|' + Array(9).fill(v).join('|') + '|'
  await mount(p, 'MessageContent.vue', { text: [row('标题'), row('---'), row('数据')].join('\n') })
  const open = button(p, '阅读表格')
  const modal = p.getByRole('dialog', { name: '表格阅读' })
  await open.tap()
  const scrim = p.locator('.modal-scrim')
  await p.evaluate(() => {
    window.escapes = 0
    window.addEventListener('keydown', (e) => {
      if (e.key === 'Escape') window.escapes++
    })
  })
  for (const kind of ['secondary', 'cross', 'cancel', 'id']) {
    await scrim.evaluate((el, kind) => {
      const pointer = (target, type, n) =>
        target.dispatchEvent(
          new PointerEvent(type, {
            pointerId: n,
            isPrimary: kind !== 'secondary',
            button: 0,
            bubbles: true,
          }),
        )
      pointer(kind === 'cross' ? el.querySelector('h2') : el, 'pointerdown', 1)
      if (kind === 'cancel') pointer(el, 'pointercancel', 1)
      pointer(el, 'pointerup', kind === 'id' ? 2 : 1)
      el.click()
    }, kind)
    // CHECK path-mid-table-gesture
    assert.ok(await modal.isVisible())
  }
  await p.keyboard.press('Escape')
  // CHECK path-mid-table-bubble
  assert.deepEqual(
    await p.evaluate(() => [escapes, document.activeElement.hasAttribute('data-open-table')]),
    [0, true],
  )
  await open.tap()
  await open.evaluate((el) => {
    window.oldFocusAttempts = 0
    el.focus = () => window.oldFocusAttempts++
  })
  await patch(p, { text: '消息已更新' })
  assert.equal(await open.count(), 0)
  await button(modal, '关闭表格阅读').click()
  await tick(p)
  // CHECK path-mid-table-old-origin
  assert.equal(await p.evaluate(() => oldFocusAttempts), 0)
  assert.equal(await modal.count(), 0)
  assert.ok(await p.getByText('消息已更新').isVisible())
})

async function editor(t) {
  const p = await component(t)
  await p.evaluate(async () => {
    document.getElementById('app').classList.add('composer')
    await window.mount(
      'ComposerInput.vue',
      {
        modelValue: '初始',
        templates: [],
        inputHistory: [],
        disabled: false,
        placeholder: '输入',
        canSendTemplate: false,
        canPasteFiles: true,
        'onUpdate:modelValue': (v) => {
          window.calls.push(['edit', v])
          window.props.modelValue = v
        },
      },
      {},
      ['pasteFiles'],
    )
  })
  await tick(p)
  return p
}

test('同帧外部草稿连续替换仅测量最终值一次，卸载时取消待执行帧', async (t) => {
  const p = await editor(t)
  const state = await p.evaluate(async () => {
    const el = document.querySelector('.composer-editor textarea')
    const ruler = document.querySelector('body > textarea[aria-hidden=true]')
    const { get } = Object.getOwnPropertyDescriptor(Element.prototype, 'scrollHeight')
    const reads = []
    Object.defineProperty(ruler, 'scrollHeight', {
      get() {
        reads.push(this.value)
        return get.call(this)
      },
    })
    const queued = new Map()
    let total = 0
    const original = window.requestAnimationFrame,
      cancel = window.cancelAnimationFrame
    window.requestAnimationFrame = (fn) => {
      if (fn.name) return original.call(window, fn)
      queued.set(++total, fn)
      return total
    }
    window.cancelAnimationFrame = (id) => queued.delete(id)
    try {
      for (const value of ['第一份', '第二份', '替换稿\n'.repeat(20)]) {
        window.props.modelValue = value
        await Vue.nextTick()
      }
      const before = [total, reads.length, queued.size]
      for (const [id, run] of queued) {
        queued.delete(id)
        run()
      }
      const measured = [...reads, el.style.height, ruler.value]
      window.props.modelValue = '再次变更'
      await Vue.nextTick()
      const scheduled = queued.size
      window.mountedApp.unmount()
      return { before, measured, cleanup: [scheduled, queued.size, ruler.isConnected] }
    } finally {
      window.requestAnimationFrame = original
      window.cancelAnimationFrame = cancel
    }
  })
  // CHECK path-mid-replace-frame
  assert.deepEqual(state.before, [1, 0, 1])
  assert.deepEqual(state.measured, ['替换稿\n'.repeat(20), '160px', ''])
  // CHECK path-mid-replace-dispose
  assert.deepEqual(state.cleanup, [1, 0, false])
})

test('富文本剪贴板为空、纯文字回退也为空时不写选区、不产生附件事件', async (t) => {
  const p = await editor(t)
  const input = p.getByLabel('会话消息输入', { exact: true })
  await input.evaluate((el) => {
    el.setSelectionRange(0, el.value.length)
    window.pasteReads = []
    Object.defineProperty(navigator, 'clipboard', {
      configurable: true,
      value: {
        read: async () => {
          pasteReads.push('rich')
          return []
        },
        readText: async () => {
          pasteReads.push('plain')
          return ''
        },
      },
    })
  })
  const paste = button(p, '粘贴文字、图片或文件')
  await paste.click()
  await p.getByText('剪贴板中没有可粘贴的内容。').waitFor()
  // CHECK path-mid-empty-paste
  assert.deepEqual(await p.evaluate(() => [pasteReads, window.calls]), [['rich', 'plain'], []])
  assert.equal(await input.inputValue(), '初始')
  assert.ok(await paste.isEnabled())
})

// The observers deliberately wait for explicit delivery. Natural viewport
// rotations and font events are covered by usage-status.test.mjs.
test('状态栏测量含间隔和留白，合并到一帧，尺寸边界变化重置展开，卸载注销全部监听', async (t) => {
  const p = await component(t)
  const result = await p.evaluate(async () => {
    const original = {
      resize: window.ResizeObserver,
      mutation: window.MutationObserver,
      frame: window.requestAnimationFrame,
      cancel: window.cancelAnimationFrame,
    }
    const queue = new Map(),
      observers = {},
      removed = []
    const listen = (name) =>
      class {
        constructor(fn) {
          this.fn = fn
          this.targets = []
          this.disconnected = false
          observers[name] = this
        }
        observe(el) {
          this.targets.push(el)
        }
        disconnect() {
          this.disconnected = true
        }
      }
    window.ResizeObserver = listen('size')
    window.MutationObserver = listen('content')
    let next = 0
    window.requestAnimationFrame = (fn) => {
      if (fn.name) return original.frame.call(window, fn)
      queue.set(++next, fn)
      return next
    }
    window.cancelAnimationFrame = (id) => queue.delete(id)
    const winRemove = window.removeEventListener
    const fontRemove = document.fonts.removeEventListener
    function watchRemove(remove) {
      return function (type, callback, ...args) {
        if (callback === observers.size?.fn) removed.push(type)
        return remove.call(this, type, callback, ...args)
      }
    }
    window.removeEventListener = watchRemove(winRemove)
    document.fonts.removeEventListener = watchRemove(fontRemove)
    try {
      await window.mount('SessionStatusBar.vue', {
        fields: ['model', 'git'],
        thread: { id: 'test', model: 'a', gitBranch: 'b' },
        limits: null,
        quotaStale: false,
        connected: true,
        canOpenSettings: true,
      })
      const root = document.querySelector('.status-strip')
      const rows = observers.content.targets
      const measures = []
      let available = 200
      const widths = [100, 90]
      Object.defineProperty(root, 'clientWidth', { get: () => available })
      root.style.padding = '0 5px'
      root.style.columnGap = '10px'
      root.style.height = '45px'
      rows.forEach(
        (row, i) =>
          (row.getBoundingClientRect = () => {
            measures.push([i, root.hasAttribute('data-measuring'), root.style.height])
            return { width: widths[i] }
          }),
      )
      const flush = async () => {
        const pending = queue.size
        for (const [id, run] of queue) {
          queue.delete(id)
          run()
        }
        await Vue.nextTick()
        return [
          pending,
          root.querySelector('.status-fold')?.getAttribute('aria-expanded') ?? null,
          root.style.height,
          root.hasAttribute('data-measuring'),
        ]
      }
      observers.size.fn()
      observers.content.fn()
      window.dispatchEvent(new Event('resize'))
      document.fonts.dispatchEvent(new Event('loadingdone'))
      const initial = await flush()
      const sampled = measures.slice()
      root.querySelector('.status-fold').click()
      await Vue.nextTick()
      observers.content.fn()
      const expanded = await flush()
      available = 210
      observers.size.fn()
      const fits = await flush()
      available = 209
      window.dispatchEvent(new Event('resize'))
      const rewrapped = await flush()
      widths[1] = 0
      available = 80
      document.fonts.dispatchEvent(new Event('loadingdone'))
      const empty = await flush()
      observers.content.fn()
      const scheduled = queue.size
      window.mountedApp.unmount()
      window.dispatchEvent(new Event('resize'))
      document.fonts.dispatchEvent(new Event('loadingdone'))
      return {
        initial,
        sampled,
        expanded,
        fits,
        rewrapped,
        empty,
        removed,
        teardown: [scheduled, queue.size, observers.size.disconnected, observers.content.disconnected],
      }
    } finally {
      Object.assign(window, {
        ResizeObserver: original.resize,
        MutationObserver: original.mutation,
        requestAnimationFrame: original.frame,
        cancelAnimationFrame: original.cancel,
      })
      window.removeEventListener = winRemove
      document.fonts.removeEventListener = fontRemove
    }
  })
  // CHECK path-mid-strip-measure
  assert.deepEqual(result.sampled, [
    [0, true, '45px'],
    [1, true, '45px'],
  ])
  assert.deepEqual(result.initial, [1, 'false', '45px', false])
  // CHECK path-mid-strip-content
  assert.deepEqual(result.expanded, [1, 'true', '45px', false])
  // CHECK path-mid-strip-threshold
  assert.deepEqual(result.fits, [1, null, '45px', false])
  // CHECK path-mid-strip-window
  assert.deepEqual(result.rewrapped, [1, 'false', '45px', false])
  // CHECK path-mid-strip-font
  assert.deepEqual(result.empty, [1, null, '45px', false])
  // CHECK path-mid-strip-dispose
  assert.deepEqual(result.teardown, [1, 0, true, true])
  assert.deepEqual(result.removed.sort(), ['loadingdone', 'resize'])
})
