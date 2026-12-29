import assert from 'node:assert/strict'
import test from 'node:test'
import { component } from '../fixtures/component.mjs'

async function bubble(t, item) {
  const page = await component(t)
  await page.evaluate(async (item) => {
    const { default: ChatItem } = await import('/src/ChatItem.vue')
    const { h, createApp, reactive } = window.Vue
    window.observers = []
    window.IntersectionObserver = class {
      constructor(fn) {
        this.notify = (visible) => fn([{ isIntersecting: visible }])
        window.observers.push(this)
      }
      observe() {
        this.connected = true
      }
      disconnect() {
        this.connected = false
      }
    }
    window.reads = []
    window.expanded = []
    const state = (window.state = reactive({ item, messageAnchor: 'old' }))
    const app = (window.app = createApp({
      render: () =>
        h(ChatItem, {
          ...state,
          loadContent(field, offset, signal) {
            return new Promise((resolve, reject) => reads.push({ field, offset, signal, resolve, reject }))
          },
          onExpandedText: (...args) => expanded.push(args),
        }),
    }))
    app.mount('#app')
  }, item)
  return page
}

test('W13-029/031/033/034/036/037 · changing anchors clears expanded text and invalidates old completions', async (t) => {
  const page = await bubble(t, { type: 'agentMessage', id: 'shared', text: 'preview', truncatedText: true })
  const result = await page.evaluate(async () => {
    const turn = () => new Promise((resolve) => setTimeout(resolve, 0))
    const next = () => document.querySelector('.content-truncated button')
    next().click()
    reads[0].resolve({ text: 'first body', nextOffset: 10 })
    await turn()
    next().click()
    state.item = { ...state.item, text: 'other preview' }
    state.messageAnchor = 'new'
    await turn()
    const aborted = reads[1].signal.aborted
    const preview = document.querySelector('.bubble').textContent.trim()
    const canRead = !next().disabled
    next().click()
    reads[1].resolve({ text: 'stale', nextOffset: null })
    await turn()
    const stillWaiting = next()?.disabled
    reads[2]?.resolve({ text: 'other body', nextOffset: null })
    await turn()
    const visible = document.querySelector('.bubble').textContent.trim()
    app.unmount()
    return { aborted, preview, canRead, stillWaiting, visible, calls: reads.map((r) => r.offset), expanded }
  })
  assert.equal(result.aborted, true)
  assert.equal(result.preview, 'other preview')
  assert.equal(result.canRead, true)
  assert.equal(result.stillWaiting, true)
  assert.equal(result.visible, 'other body')
  assert.deepEqual(result.calls, [0, 10, 0])
  assert.deepEqual(result.expanded, [['old', 'first body'], ['old'], ['new', 'other body'], ['new']])
})

test('W13-030/032/035/036 · a non-advancing text offset keeps the authorized prefix available for retry', async (t) => {
  const page = await bubble(t, { type: 'userMessage', id: 'unique', text: 'part', truncatedText: true })
  const result = await page.evaluate(async () => {
    const stages = []
    for (const [text, nextOffset] of [
      ['abc', 3],
      ['old-1', 3],
      ['old-2', 1],
      ['old-3', Number.MAX_VALUE],
      ['def', null],
    ]) {
      document.querySelector('.content-truncated button').click()
      reads.at(-1).resolve({ text, nextOffset })
      await new Promise((resolve) => setTimeout(resolve, 0))
      stages.push([
        document.querySelector('.bubble').textContent,
        !!document.querySelector('.content-truncated .error'),
      ])
    }
    return { offsets: reads.map((r) => r.offset), stages, expanded }
  })
  assert.deepEqual(result.offsets, [0, 3, 3, 3, 3])
  assert.deepEqual(result.stages, [
    ['abc', false],
    ['abc', true],
    ['abc', true],
    ['abc', true],
    ['abcdef', false],
  ])
  assert.deepEqual(result.expanded, [
    ['old', 'abc'],
    ['old', 'abcdef'],
  ])
})

test('W13-023/026/027 · refreshing the same image row must not trigger an automatic retry', async (t) => {
  const page = await component(t)
  const result = await page.evaluate(async () => {
    const { useMessageBody } = await import('/src/features/conversation/messageBody.ts')
    const { createApp, reactive, shallowRef, nextTick } = window.Vue
    const observers = [],
      reads = []
    window.IntersectionObserver = class {
      constructor(fn) {
        this.notify = () => fn([{ isIntersecting: true }])
      }
      observe() {
        observers.push(this)
      }
      disconnect() {
        this.notify = () => {}
      }
    }
    const state = reactive({
      item: { type: 'userMessage', id: 'same', text: '[image]', imageLines: [0] },
      loadContent(_field, _offset, signal) {
        return new Promise((resolve) => reads.push({ signal, resolve }))
      },
    })
    // Production useTemplateRef returns the shallow ref itself. The development
    // readonly wrapper would hide the force-trigger behavior of multi-source watches.
    const box = shallowRef(null)
    let body
    const app = createApp({
      setup() {
        body = useMessageBody(state, box, () => {})
        return () => null
      },
    })
    app.mount('#app')
    box.value = document.createElement('div')
    await nextTick()
    const refresh = async (clientId) => {
      state.item = { ...state.item, clientId, imageLines: [0] }
      await nextTick()
      for (const observer of observers) observer.notify()
    }
    observers[0].notify()
    // The live message omits clientId, the v2 history DTO may send null.
    await refresh(null)
    const active = !reads[0].signal.aborted
    reads[0].resolve({ images: [null] })
    await new Promise((resolve) => setTimeout(resolve, 0))
    await refresh()
    const retry = body.failed.value
    const count = reads.length
    await refresh('replacement')
    app.unmount()
    return { active, count, retry, afterReplacement: reads.length }
  })
  assert.deepEqual(result, { active: true, count: 1, retry: true, afterReplacement: 2 })
})

test('W13-023/024/026/027/028 · image observations and pending reads belong to one rendered message', async (t) => {
  const page = await bubble(t, {
    type: 'userMessage',
    id: 'shared',
    text: 'caption\n[image]',
    imageLines: [1],
  })
  const result = await page.evaluate(async () => {
    const { nextTick } = window.Vue
    const canvas = document.createElement('canvas')
    const data = canvas.toDataURL('image/jpeg')
    observers[0].notify(true)
    state.messageAnchor = 'new'
    await nextTick()
    const aborted = reads[0].signal.aborted
    const replaced = observers.length
    observers[0].notify(true)
    const staleCount = reads.length
    const current = observers.at(-1)
    current.notify(true)
    current.notify(true)
    const duplicateCount = reads.length
    reads[0].resolve({ images: [data] })
    reads.at(-1).resolve({ images: ['https://example.invalid/image.jpg'] })
    await new Promise((resolve) => setTimeout(resolve, 0))
    const retry = document.querySelector('.bubble button.outline')
    const fallback =
      document.querySelector('.bubble').textContent.includes('caption') &&
      !!retry &&
      !document.querySelector('img')
    retry?.click()
    app.unmount()
    const cancelled = reads.at(-1).signal.aborted
    current.notify(true)
    return { aborted, replaced, staleCount, duplicateCount, fallback, cancelled, count: reads.length }
  })
  assert.equal(result.aborted, true)
  assert.equal(result.replaced, 2)
  assert.equal(result.staleCount, 1)
  assert.equal(result.duplicateCount, 2)
  assert.equal(result.fallback, true)
  assert.equal(result.cancelled, true)
  assert.equal(result.count, 3)
})

test('W13-004/005/006/091/092/093 · only the latest copy action on a live button may display feedback', async (t) => {
  const page = await bubble(t, { type: 'agentMessage', id: 'reply', text: '~~~js\nlet x = 0\n~~~' })
  const rows = await page.evaluate(async () => {
    const copies = []
    Object.defineProperty(navigator, 'clipboard', {
      configurable: true,
      value: {
        writeText: () => new Promise((resolve, reject) => copies.push({ resolve, reject })),
      },
    })
    let fallbacks = 0
    document.execCommand = () => {
      fallbacks++
      return false
    }
    const tick = () => new Promise((resolve) => setTimeout(resolve, 0))
    const results = []
    for (const node of document.querySelectorAll('.copy-message, [data-copy-code]')) {
      node.click()
      node.click()
      copies.at(-1).resolve()
      await tick()
      const label = node.textContent
      copies.at(-2).reject(new Error('delayed'))
      await tick()
      results.push([label, node.textContent])
    }
    return { results, fallbacks }
  })
  assert.equal(rows.fallbacks, 0)
  assert.equal(rows.results.length, 2)
  assert.deepEqual(rows.results[0], ['已复制', '已复制'])
  assert.deepEqual(rows.results[1], ['已复制', '已复制'])
})

test('W13-139/145/146/147/187 · worker startup, duplicate completion and invalid layout are safely contained', async (t) => {
  const page = await component(t)
  const result = await page.evaluate(async () => {
    const { renderFlowchart } = await import('/src/flowchart.ts')
    const workers = []
    const sample = {
      svg: '<svg xmlns="http://www.w3.org/2000/svg"><g><path/></g></svg>',
      width: 30,
      height: 40,
    }
    const responses = [
      null,
      { ...sample, width: NaN },
      { ...sample, height: 0 },
      { ...sample, width: 12001 },
      sample,
    ]
    window.Worker = class {
      stops = 0
      constructor() {
        workers.push(this)
      }
      postMessage() {
        const data = responses.shift()
        if (!data) throw new Error('post failed')
        const callback = this.onmessage
        queueMicrotask(() => {
          callback({ data })
          callback({ data })
        })
      }
      terminate() {
        this.stops++
      }
    }
    const results = await Promise.all(
      responses.map(async () => {
        const response = await renderFlowchart('flowchart LR\nX --> Y', new AbortController().signal)
        if (typeof response === 'string' || !response) return response
        return [response.width, response.height]
      }),
    )
    return { results, stops: workers.map((worker) => worker.stops) }
  })
  assert.deepEqual(result.stops, [1, 1, 1, 1, 1])
  assert.deepEqual(result.results, ['unavailable', null, null, null, [30, 40]])
})

test('W13-136/137/138/148 · one layout per connected chart slot survives surrounding Markdown changes', async (t) => {
  const page = await component(t)
  await page.evaluate(async () => {
    const { default: Content } = await import('/src/MessageContent.vue')
    const { createApp, h, ref } = window.Vue
    window.observations = []
    window.IntersectionObserver = class {
      constructor(fn) {
        this.fn = fn
      }
      observe(el) {
        this.el = el
        observations.push(this)
      }
      disconnect() {
        this.gone = true
      }
    }
    window.tasks = []
    window.Worker = class {
      postMessage(source) {
        tasks.push(source)
        queueMicrotask(() =>
          this.onmessage({
            data: {
              svg: '<svg xmlns="http://www.w3.org/2000/svg"><g><path/></g></svg>',
              width: 30,
              height: 40,
            },
          }),
        )
      }
      terminate() {}
    }
    const left = '~~~mermaid\nflowchart LR\nA --> B\n~~~'
    const right = '~~~mermaid\nflowchart LR\nC --> D\n~~~'
    const text = ref(left + '\n\n' + right)
    window.replaceLeft = () => {
      text.value = 'plain\n\n' + right
    }
    window.mount = createApp({ render: () => h(Content, { text: text.value }) })
    window.mount.mount('#app')
  })
  await page.waitForFunction(() => observations.length === 2)
  await page.evaluate(() => {
    const active = observations[1]
    active.fn([{ isIntersecting: true }])
    active.fn([{ isIntersecting: true }])
  })
  const source = page.locator('.flowchart-panel button').filter({ hasText: '源码' })
  await page.evaluate(() => {
    window.ResizeObserver = undefined
  })
  await page.getByRole('button', { name: '放大查看流程图' }).click({ timeout: 4000 })
  await page.getByRole('region', { name: '流程图，可双向滚动' }).waitFor({ timeout: 4000 })
  await page.getByRole('button', { name: '关闭流程图' }).click()
  await source.click({ timeout: 4000 })
  const result = await page.evaluate(async () => {
    const slot = document.querySelectorAll('.flowchart-slot')[1]
    const panel = slot.querySelector('.flowchart-panel')
    replaceLeft()
    await window.Vue.nextTick()
    await window.Vue.nextTick()
    const current = document.querySelector('.flowchart-slot')
    const first = {
      sameSlot: current === slot,
      panelPreserved: panel === current.querySelector('.flowchart-panel'),
      mode: !!current.querySelector('.show-source'),
    }
    mount.unmount()
    for (const observer of observations) observer.fn([{ isIntersecting: true }])
    await new Promise((resolve) => setTimeout(resolve, 0))
    return { ...first, count: tasks.length, stopped: observations.every((o) => o.gone) }
  })
  assert.equal(result.sameSlot, true)
  assert.equal(result.mode, true)
  assert.equal(result.panelPreserved, true)
  assert.equal(result.count, 1)
  assert.equal(result.stopped, true)
})

test('W13-021/023/024/026 · without visibility observation only a manual retry requests a JPEG thumbnail', async (t) => {
  const page = await bubble(t, {
    type: 'userMessage',
    id: 'image',
    text: 'caption\n[image]',
    imageLines: [1],
  })
  await page.evaluate(async () => {
    window.IntersectionObserver = undefined
    state.messageAnchor = 'next'
    await window.Vue.nextTick()
  })
  assert.equal(await page.evaluate(() => reads.length), 0)
  const retry = page.locator('.bubble button.outline')
  await retry.click({ timeout: 4000 })
  const loaded = await page.evaluate(() => {
    const image = document.createElement('canvas').toDataURL('image/jpeg')
    reads[0].resolve({ images: [image] })
    return reads.map(({ field, offset }) => [field, offset])
  })
  assert.deepEqual(loaded, [['images', 0]])
  const image = page.locator('.attachment-thumb img')
  await image.waitFor({ timeout: 4000 })
  assert.ok((await image.getAttribute('src')).startsWith('data:image/jpeg;base64,'))
  assert.equal(await retry.count(), 0)
  assert.ok(!(await page.locator('.bubble').innerText()).includes('[image]'))
})

test('W13-024/026/027/028 · changing messages cancels a manual thumbnail retry without IntersectionObserver', async (t) => {
  const page = await bubble(t, { type: 'userMessage', id: 'same', text: '[image]', imageLines: [0] })
  const observed = await page.evaluate(async () => {
    window.IntersectionObserver = undefined
    const retry = () => document.querySelector('.bubble button.outline')?.click()
    state.messageAnchor = 'one'
    await window.Vue.nextTick()
    retry()
    state.messageAnchor = 'two'
    await window.Vue.nextTick()
    const cancelled = reads[0].signal.aborted
    reads[0].resolve({ images: [document.createElement('canvas').toDataURL('image/jpeg')] })
    await window.Vue.nextTick()
    await window.Vue.nextTick()
    const stale = !!document.querySelector('.bubble img')
    retry()
    app.unmount()
    return { cancelled, stale, calls: reads.length, stopped: reads.at(-1).signal.aborted }
  })
  assert.deepEqual(observed, { cancelled: true, stale: false, calls: 2, stopped: true })
})

test('W13-038/097/101/104/107/122 · raw formulas and a keyboard-readable table survive missing optional renderers', async (t) => {
  const page = await component(t, { width: 375, height: 650 })
  const formula = page.waitForRequest('**/src/mathRenderer.ts*', { timeout: 4000 })
  await page.route('**/src/mathRenderer.ts*', (route) => route.abort())
  await page.evaluate(async () => {
    const { default: Content } = await import('/src/MessageContent.vue')
    window.ResizeObserver = undefined
    const { createApp, h } = window.Vue
    const text = '$x+1$\n\n| A | B | C | D | E | F |\n|---|---|---|---|---|---|\n| 1 | 2 | 3 | 4 | 5 | 6 |'
    createApp({ render: () => h(Content, { text }) }).mount('#app')
  })
  await formula
  assert.equal(await page.locator('.rc-math-source').innerText(), '$x+1$')
  const opener = page.locator('.wide-table button[data-open-table]')
  await opener.click({ timeout: 4000 })
  assert.equal(await page.locator('.table-reader tbody td').count(), 6)
  await page.keyboard.press('Escape')
  assert.equal(await page.locator('.table-reader').count(), 0)
  assert.equal(await opener.evaluate((button) => document.activeElement === button), true)
})
