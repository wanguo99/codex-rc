import { engine } from '../fixture-browser.mjs'

// Use browser hit testing where CDP is available, preserving the same swipe
// direction for engines which only expose tap through Playwright.
export async function touchDrag(page) {
  const cdp = engine === 'chromium' ? await page.context().newCDPSession(page) : null
  return async (target, x, dx, dy = 0) => {
    if (!cdp) return swipe(target, x, dx, dy)
    const rect = await target.boundingBox()
    const y = rect.y + Math.min(50, rect.height / 2)
    for (let i = 0; i <= 6; i++)
      await cdp.send('Input.dispatchTouchEvent', {
        type: i ? 'touchMove' : 'touchStart',
        touchPoints: [{ x: x + (dx * i) / 6, y: y + (dy * i) / 6 }],
      })
    await cdp.send('Input.dispatchTouchEvent', { type: 'touchEnd', touchPoints: [] })
  }
}

export async function swipe(target, x, dx, dy = 0, kind = 'touchend') {
  await target.evaluate(
    (el, { x, dx, dy, kind }) => {
      const touch = (type, cx, cy) => {
        const e = new Event(type, { bubbles: true, cancelable: true })
        const points = [{ identifier: 7, clientX: cx, clientY: cy }]
        Object.defineProperties(e, {
          touches: { value: type === 'touchend' ? [] : points },
          changedTouches: { value: points },
        })
        el.dispatchEvent(e)
      }
      touch('touchstart', x, 200)
      touch('touchmove', x + dx / 2, 200 + dy / 2)
      if (kind !== 'hold') touch(kind, x + dx, 200 + dy)
    },
    { x, dx, dy, kind },
  )
}
