import assert from 'node:assert/strict'
import test from 'node:test'
import { component } from '../fixtures/component.mjs'

test('W07-002 pending badge caps its text but announces the exact count', async (t) => {
  const page = await component(t)
  await page.evaluate(async () => {
    const { default: ToolRail } = await import('/src/features/navigation/ToolRail.vue')
    const attentionCount = Vue.ref(0)
    Vue.createApp({
      render: () =>
        Vue.h(ToolRail, {
          drawer: false,
          expanded: false,
          pinned: false,
          mobile: false,
          attentionCount: attentionCount.value,
          theme: 'light',
          themePreference: 'system',
        }),
    }).mount('#app')
    window.setCount = (count) => {
      attentionCount.value = count
      return Vue.nextTick()
    }
  })
  const sessions = page.getByRole('button', { name: /^会话列表/ })
  const badge = sessions.locator('.rail-badge')
  for (const [value, label] of [
    [0, null],
    [1, '1'],
    [99, '99'],
    [100, '99+'],
    [101, '99+'],
    [0, null],
  ]) {
    await page.evaluate((n) => window.setCount(n), value)
    const title = value ? value + ' 个待处理会话' : null
    assert.equal(await sessions.getAttribute('aria-current'), 'page')
    assert.equal(await sessions.getAttribute('aria-label'), value ? '会话列表 ' + label : '会话列表')
    assert.equal(await sessions.getAttribute('aria-description'), title)
    assert.equal(await badge.count(), value ? 1 : 0)
    if (value) {
      assert.equal(await badge.textContent(), label)
      assert.equal(await badge.getAttribute('title'), title)
    }
  }
})

// Mount only the workspace navigation and its runtime. This keeps unrelated
// animation frames and viewport observers out of the scheduler measurements.
async function sampleViewport(t, events, action) {
  const page = await component(t, { width: 390, height: 844 })
  return page.evaluate(
    async ({ events, action }) => {
      const { useWorkspaceNavigation } = await import('/src/features/navigation/useWorkspaceNavigation.ts')
      const { useWorkspaceRuntime } = await import('/src/application/runtime/useWorkspaceRuntime.ts')
      const { viewportBounds } = await import('/src/shared/browser/viewport.ts')
      const listeners = new Map()
      class Viewport extends EventTarget {
        addEventListener(type, callback, options) {
          super.addEventListener(type, callback, options)
          const set = listeners.get(type) ?? new Set()
          listeners.set(type, set)
          set.add(callback)
          options?.signal?.addEventListener('abort', () => set.delete(callback), { once: true })
        }
        removeEventListener(type, callback, options) {
          super.removeEventListener(type, callback, options)
          listeners.get(type)?.delete(callback)
        }
      }
      const visual = Object.assign(new Viewport(), {
        scale: 1,
        width: innerWidth,
        height: innerHeight - 200,
        offsetTop: 12,
        offsetLeft: 0,
      })
      Object.defineProperty(window, 'visualViewport', { value: visual, configurable: true })
      const request = window.requestAnimationFrame.bind(window)
      const cancel = window.cancelAnimationFrame.bind(window)
      const pending = new Set()
      let scheduled = 0
      let runs = 0
      let cancelled = 0
      window.requestAnimationFrame = (callback) => {
        scheduled++
        const id = request((time) => {
          pending.delete(id)
          runs++
          callback(time)
        })
        pending.add(id)
        return id
      }
      window.cancelAnimationFrame = (id) => {
        if (pending.delete(id)) cancelled++
        cancel(id)
      }
      const root = document.documentElement
      // A single callback can still write layout twice. Count actual commits.
      const set = CSSStyleDeclaration.prototype.setProperty
      let commits = 0
      CSSStyleDeclaration.prototype.setProperty = function (name, ...args) {
        if (this === root.style && name === '--app-height') commits++
        return set.call(this, name, ...args)
      }
      const sample = () => ({
        commits,
        height: root.style.getPropertyValue('--app-height'),
        top: root.style.getPropertyValue('--app-top'),
        keyboard: root.classList.contains('rc-keyboard-open'),
        fitted: root.classList.contains('rc-mobile-viewport'),
        listeners: ['resize', 'scroll'].map((name) => listeners.get(name)?.size ?? 0),
        frames: [scheduled, runs, pending.size, cancelled],
      })
      const noop = () => {}
      const app = Vue.createApp({
        setup() {
          const navigation = useWorkspaceNavigation({
            restoreFocus: noop,
            leavePage: noop,
            clearLocator: noop,
          })
          const runtime = useWorkspaceRuntime({
            mount: navigation.observe,
            read: async () => true,
            begin: noop,
            finish: noop,
            release: noop,
            probing: () => false,
            poll: noop,
            report(error) {
              throw error
            },
            defer: noop,
          })
          Vue.onMounted(runtime.start)
          Vue.onBeforeUnmount(runtime.stop)
          return () => null
        },
      })
      app.mount('#app')
      // The waiting frames bypass the counter and use the browser's real clock.
      const frame = () => new Promise(request)
      await frame()
      const initial = sample()
      for (const [type, height, offsetTop] of events) {
        Object.assign(visual, { height, offsetTop })
        visual.dispatchEvent(new Event(type))
      }
      const queued = sample()
      if (action === 'unmount') {
        app.unmount()
        const stopped = sample()
        visual.dispatchEvent(new Event('scroll'))
        visual.dispatchEvent(new Event('resize'))
        window.dispatchEvent(new Event('resize'))
        await frame()
        return { initial, queued, stopped, final: sample() }
      }
      await frame()
      const first = sample()
      await frame()
      const next = sample()
      let fallback
      if (action === 'fallback') {
        Object.defineProperty(window, 'visualViewport', { value: undefined })
        window.dispatchEvent(new Event('resize'))
        await frame()
        fallback = {
          state: sample(),
          bounds: viewportBounds('layout-scale'),
          width: innerWidth,
          height: innerHeight,
        }
      }
      app.unmount()
      return { initial, queued, first, next, fallback }
    },
    { events, action },
  )
}

const initialLayout = {
  commits: 1,
  height: '644px',
  top: '12px',
  keyboard: true,
  fitted: true,
  listeners: [1, 1],
  frames: [1, 1, 0, 0],
}

function checkBurst({ initial, queued, first, next }, height, top) {
  assert.deepEqual(initial, initialLayout)
  assert.deepEqual(queued, { ...initialLayout, frames: [2, 1, 1, 0] })
  assert.deepEqual(first, { ...initialLayout, height, top, commits: 2, frames: [2, 2, 0, 0] })
  assert.deepEqual(next, first)
}

test('W07-062 three viewport resizes commit the last height once and clamp negative top', async (t) => {
  const run = await sampleViewport(t, [
    ['resize', 511, 9],
    ['resize', 526, 1],
    ['resize', 497, -14],
  ])
  checkBurst(run, '497px', '0px')
})

test('W07-063 scroll and resize coalesce, loss of visualViewport restores window dimensions', async (t) => {
  const run = await sampleViewport(
    t,
    [
      ['scroll', 593, 4],
      ['resize', 512, 10],
      ['scroll', 511, 17],
    ],
    'fallback',
  )
  checkBurst(run, '511px', '17px')
  const { state, bounds, width, height } = run.fallback
  assert.deepEqual(bounds, { visual: false, top: 0, left: 0, width, height })
  assert.deepEqual(state, {
    commits: 2,
    height: '',
    top: '',
    keyboard: false,
    fitted: false,
    listeners: [1, 1],
    frames: [3, 3, 0, 0],
  })
})

test('W07-066 unmount cancels the outstanding frame and detaches both viewport observers', async (t) => {
  const { initial, queued, stopped, final } = await sampleViewport(t, [['resize', 540, 25]], 'unmount')
  assert.deepEqual(initial, initialLayout)
  assert.deepEqual(queued, { ...initialLayout, frames: [2, 1, 1, 0] })
  assert.deepEqual(stopped, {
    commits: 1,
    height: '',
    top: '',
    keyboard: false,
    fitted: false,
    listeners: [0, 0],
    frames: [2, 1, 0, 1],
  })
  assert.deepEqual(final, stopped)
})
