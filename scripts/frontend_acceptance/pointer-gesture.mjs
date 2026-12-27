// Only for Firefox and WebKit in the private lab. Playwright exposes native
// tap but no CDP drag here. Use the real browser's pointerdown, capture and
// pointerup. Inject movement while the native release is in capture phase:
// doing this earlier transforms the rows underneath the stationary tap and
// WebKit re-targets its release to a different row. No capture stubbing.
import assert from 'node:assert/strict'

export function touchDrag(page) {
  return async (target, x, dx, dy) => {
    const box = await target.boundingBox()
    const y = box.y + box.height / 2
    const recorded = await target.evaluateHandle(
      (el, delta) => {
        const events = []
        el.addEventListener(
          'pointerdown',
          (e) => {
            events.push([e.type, e.pointerType, e.isTrusted, el.hasPointerCapture(e.pointerId)])
          },
          { once: true },
        )
        el.addEventListener(
          'pointerup',
          (e) => {
            const move = new PointerEvent('pointermove', {
              bubbles: true,
              cancelable: true,
              isPrimary: true,
              pointerId: e.pointerId,
              pointerType: e.pointerType,
              buttons: 1,
              clientX: e.clientX + delta.dx,
              clientY: e.clientY + delta.dy,
            })
            el.dispatchEvent(move)
            events.push([move.type, move.isTrusted])
          },
          { once: true, capture: true },
        )
        el.addEventListener('pointerup', (e) => events.push([e.type, e.pointerType, e.isTrusted]), {
          once: true,
        })
        return events
      },
      { dx, dy },
    )
    try {
      await page.touchscreen.tap(x, y)
      await page.waitForFunction((events) => events.length >= 3, recorded, { timeout: 3000 })
      assert.deepEqual(await recorded.jsonValue(), [
        ['pointerdown', 'touch', true, true],
        ['pointermove', false],
        ['pointerup', 'touch', true],
      ])
    } finally {
      await recorded.dispose()
    }
  }
}
