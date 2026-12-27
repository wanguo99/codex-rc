import { assert, component, mount, patch, test } from './harness.mjs'

async function session(t) {
  const p = await component(t)
  await mount(
    p,
    'SessionRow.vue',
    {
      thread: { id: 'sample', title: '示例会话' },
      attention: false,
      statusTone: 'idle',
      selected: false,
      pinned: false,
      unread: false,
      initials: '样',
      device: '设备',
      statusText: '空闲',
      scopedKey: 'fixture',
      reorderable: true,
      dragging: false,
    },
    ['select', 'dragStart', 'dragMove', 'dragCancel', 'dragEnd', 'actionsChange', 'batchToggle'],
  )
  return p
}

test('session row prevents native dragstart in ordinary, locked, batch and action layouts', async (t) => {
  const p = await session(t)
  for (const state of [
    { reorderable: true },
    { reorderable: false },
    { reorderable: true, batch: { checked: false, disabled: false } },
    { batch: null, quickActions: { open: true, pin: { disabled: false } } },
  ]) {
    await patch(p, state)
    const actual = await p.locator('.session-title-text').evaluate((el) => {
      let reachedParent = false
      const listener = () => (reachedParent = true)
      const root = el.closest('.thread-entry')
      root.addEventListener('dragstart', listener, { once: true })
      const event = new DragEvent('dragstart', { cancelable: true, bubbles: true })
      const allowed = el.dispatchEvent(event)
      root.removeEventListener('dragstart', listener)
      return [
        allowed,
        event.defaultPrevented,
        reachedParent,
        document.querySelectorAll('.drag-preview').length,
        window.calls.map(([action]) => action),
      ]
    })
    // CHECK auto-row-native-drag
    assert.deepEqual(actual, [false, true, true, 0, []])
  }
})

test('session touch capture protects active drag and yields to scrolling at seven pixels', async (t) => {
  const p = await session(t)
  const actual = await p.locator('.thread-row').evaluate((el) => {
    let pending,
      bubbleCount = 0
    const timeout = window.setTimeout.bind(window)
    const clear = window.clearTimeout.bind(window)
    window.setTimeout = (fn, ms, ...args) => {
      if (ms !== 350) return timeout(fn, ms, ...args)
      pending = fn
      return 1000000
    }
    window.clearTimeout = (id) => {
      if (id === 1000000) pending = undefined
      else clear(id)
    }
    el.setPointerCapture = () => {}
    el.hasPointerCapture = () => true
    el.parentElement.addEventListener('touchmove', () => {
      bubbleCount++
    })
    const pointer = (name, clientX) =>
      el.dispatchEvent(
        new PointerEvent(name, {
          bubbles: true,
          cancelable: true,
          pointerId: 1,
          pointerType: 'touch',
          isPrimary: true,
          button: 0,
          clientX,
          clientY: 20,
        }),
      )
    const move = (cancelable = true) => [
      el.dispatchEvent(new Event('touchmove', { bubbles: true, cancelable })),
      bubbleCount,
      !!document.querySelector('.drag-preview'),
    ]
    pointer('pointerdown', 50)
    pointer('pointermove', 56)
    const before = [!!pending, ...move()]
    pending()
    const active = move()
    const passive = move(false)
    pointer('pointercancel', 56)
    const canceled = move()
    pointer('pointerdown', 50)
    pointer('pointermove', 57)
    const scrolled = [!!pending, ...move()]
    const clicked = el.dispatchEvent(new MouseEvent('click', { detail: 1, cancelable: true, bubbles: true }))
    return {
      before,
      active,
      passive,
      canceled,
      scrolled,
      clicked,
      actions: window.calls.map(([event]) => event),
    }
  })
  // CHECK auto-row-scroll-lock
  assert.deepEqual(actual.before, [true, true, 1, false])
  assert.deepEqual(actual.active, [false, 1, true])
  assert.deepEqual(actual.passive, [true, 2, true])
  assert.deepEqual(actual.canceled, [true, 3, false])
  // CHECK auto-row-scroll-threshold
  assert.deepEqual(actual.scrolled, [false, true, 4, false])
  assert.equal(actual.clicked, false)
  assert.deepEqual(actual.actions, ['dragStart', 'dragCancel'])
})
