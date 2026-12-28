import assert from 'node:assert/strict'
import test from 'node:test'
import { component } from '../fixtures/component.mjs'

test('W12-254/255 · observer callbacks already queued for a previous scroll root cannot hide or remount a row', async (t) => {
  const page = await component(t)
  const result = await page.evaluate(async () => {
    const { default: Block } = await import('/src/TranscriptBlock.vue')
    const { h, ref, createApp, nextTick } = window.Vue
    const oldRoot = document.body,
      newRoot = document.documentElement
    const root = ref(oldRoot)
    const pins = ref(false)
    const observed = [],
      sizes = []
    window.IntersectionObserver = class {
      constructor(fn) {
        this.fn = fn
        observed.push(this)
      }
      observe() {
        this.active = true
      }
      disconnect() {
        this.active = false
      }
    }
    window.ResizeObserver = class {
      constructor(fn) {
        this.fn = fn
        sizes.push(this)
      }
      observe() {
        this.active = true
      }
      disconnect() {
        this.active = false
      }
    }
    const mount = createApp({
      render: () =>
        h(
          Block,
          { root: root.value, enabled: true, pinned: pins.value, signature: 'one' },
          {
            default: () => h('button', { style: 'display:block;height:42px' }, 'synthetic'),
          },
        ),
    })
    mount.mount('#app')
    await nextTick()
    observed[0].fn([{ isIntersecting: false }])
    await nextTick()
    const firstHidden = !!document.querySelector('.turn-placeholder')
    root.value = newRoot
    await nextTick()
    await nextTick()
    const state = () => [
      !!document.querySelector('.turn button'),
      document.querySelector('.turn').getAttribute('aria-hidden'),
    ]
    const active = () => [...observed, ...sizes].map((o) => o.active)
    const current = active()
    observed[0].fn([{ isIntersecting: false }])
    await nextTick()
    const staleHide = state()
    observed[1].fn([{ isIntersecting: false }])
    await nextTick()
    const hidden = state()
    observed[0].fn([{ isIntersecting: true }])
    sizes[0].fn([])
    await nextTick()
    const staleShow = state()
    pins.value = true
    await nextTick()
    const pinned = state()
    mount.unmount()
    return { firstHidden, current, staleHide, hidden, staleShow, pinned, after: active() }
  })
  assert.equal(result.firstHidden, true)
  assert.deepEqual(result.current, [false, true, false, true])
  assert.deepEqual(result.staleHide, [true, null])
  assert.deepEqual(result.hidden, [false, 'true'])
  assert.deepEqual(result.staleShow, result.hidden)
  assert.deepEqual(result.pinned, [true, null])
  assert.deepEqual(result.after, [false, false, false, false])
})

test('W12-124/125/126 · a stale timeline resize after root replacement or unmount cannot pin the old view', async (t) => {
  const { openReader } = await import('./reader.mjs')
  const originalCancel = Object.getOwnPropertyDescriptor(globalThis, 'cancelAnimationFrame')
  const { reader, unmount, drain } = openReader(t)
  const callbacks = []
  const frames = new Map()
  let id = 0
  function paint() {
    for (const [key, run] of [...frames]) if (frames.delete(key)) run()
  }
  const viewport = () => ({ scrollTop: 4, scrollHeight: 1000, clientWidth: 300, clientHeight: 100 })
  for (const [name, value] of Object.entries({
    requestAnimationFrame(run) {
      frames.set(++id, run)
      return id
    },
    cancelAnimationFrame: (key) => frames.delete(key),
    ResizeObserver: class {
      constructor(fn) {
        callbacks.push(fn)
      }
      observe() {}
      disconnect() {}
    },
  })) {
    const before =
      name === 'cancelAnimationFrame' ? originalCancel : Object.getOwnPropertyDescriptor(globalThis, name)
    Object.defineProperty(globalThis, name, { configurable: true, value })
    t.after(() => (before ? Object.defineProperty(globalThis, name, before) : delete globalThis[name]))
  }
  const old = viewport()
  reader.content.value = {}
  reader.chat.value = old
  await drain()
  callbacks[0]()
  assert.equal(frames.size, 1)
  const current = viewport()
  reader.chat.value = current
  await drain()
  assert.equal(frames.size, 0)
  callbacks[0]()
  paint()
  assert.equal(old.scrollTop, 4)
  callbacks[1]()
  callbacks[1]()
  assert.equal(frames.size, 1)
  assert.equal(current.scrollTop, 4)
  paint()
  assert.equal(current.scrollTop, 1000)
  current.scrollTop = 7
  callbacks[1]()
  unmount()
  assert.equal(frames.size, 0)
  callbacks[1]()
  paint()
  assert.equal(current.scrollTop, 7)
})

test('W12-128 · a reflow before ResizeObserver keeps a retried reply in view unless the user scrolled', async (t) => {
  const { openReader } = await import('./reader.mjs')
  const { reader } = openReader(t)
  for (const [key, value] of Object.entries({ requestAnimationFrame: () => 1, KeyboardEvent: class {} })) {
    const before = Object.getOwnPropertyDescriptor(globalThis, key)
    Object.defineProperty(globalThis, key, { configurable: true, value })
    t.after(() => (before ? Object.defineProperty(globalThis, key, before) : delete globalThis[key]))
  }
  let y = 400
  const view = {
    clientWidth: 800,
    clientHeight: 559,
    scrollHeight: 5363,
    get scrollTop() {
      return y
    },
    set scrollTop(value) {
      y = Math.min(value, this.scrollHeight - this.clientHeight)
    },
  }
  reader.chat.value = view
  reader.followReply()
  assert.equal(y, 4804)
  // The failed bubble disappears and its replacement is measured. The browser
  // can clamp the offset and deliver scroll before the new height is observed.
  view.scrollTop -= 40
  view.scrollHeight += 40
  reader.scroll()
  assert.equal(y, 4844)
  assert.equal(reader.following.value, true)
  reader.intent()
  view.scrollTop -= 200
  view.scrollHeight += 40
  reader.scroll()
  assert.equal(y, 4644)
  assert.equal(reader.following.value, false)
})
