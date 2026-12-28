// Playwright only exposes tap in these engines. Keep real mouse coordinates,
// pointer ID, button lifetime and capture. Feed synthetic touch events through
// the same row handlers so the full long-press timer and drop checks still run.
// Chromium separately exercises native touch dispatch through CDP.
import assert from 'node:assert/strict'

export async function heldPointer(page, moves = 1) {
  const state = await page.evaluateHandle(() => {
    const controller = new AbortController()
    const log = []
    let held
    function relay(event) {
      if (!event.isTrusted || event.pointerType !== 'mouse') return
      if (event.type === 'pointerdown') held = event.pointerId
      if (event.pointerId !== held) return
      event.stopImmediatePropagation()
      const touch = new PointerEvent(event.type, {
        pointerType: 'touch',
        pointerId: held,
        isPrimary: true,
        bubbles: true,
        cancelable: true,
        clientX: event.clientX,
        clientY: event.clientY,
        button: event.button,
        buttons: event.buttons,
      })
      event.target.dispatchEvent(touch)
      log.push([event.type, touch.isTrusted])
      if (event.type === 'pointerup') controller.abort()
    }
    for (const type of ['pointerdown', 'pointermove', 'pointerup'])
      window.addEventListener(type, relay, { capture: true, signal: controller.signal })
    return { log, controller }
  })
  return {
    async send(method, { type, touchPoints }) {
      assert.equal(method, 'Input.dispatchTouchEvent')
      if (type === 'touchEnd') return page.mouse.up()
      const [{ x, y }] = touchPoints
      await page.mouse.move(x, y)
      if (type === 'touchStart') await page.mouse.down()
      else assert.equal(type, 'touchMove')
    },
    async detach() {
      const events = await state.evaluate(({ log, controller }) => {
        controller.abort()
        return log
      })
      await state.dispose()
      assert.deepEqual(events, [
        ['pointerdown', false],
        ...Array.from({ length: moves }, () => ['pointermove', false]),
        ['pointerup', false],
      ])
    },
  }
}
