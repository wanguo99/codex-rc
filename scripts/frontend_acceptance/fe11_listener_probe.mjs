// Check the observer itself independently of the production component.
import assert from 'node:assert/strict'
import test from 'node:test'
import { engine, launchFixtureBrowser } from '../../frontend/tests/fixture-browser.mjs'
import { trackGeometryListeners } from './case_groups/interaction_layout.mjs'

for (const mode of ['remove', 'abort', 'wrongCapture', 'leak']) {
  test('W18-618 native listener probe · ' + mode + ' · ' + engine, async (t) => {
    const browser = await launchFixtureBrowser()
    t.after(() => browser.close())
    const page = await browser.newPage()
    await page.evaluate(trackGeometryListeners)
    const counts = await page.evaluate((cleanup) => {
      const controller = new AbortController()
      const opts = { capture: true, signal: controller.signal }
      const events = [
        [window, ['resize', 'scroll', 'blur']],
        [window.visualViewport, ['resize', 'scroll']],
        [document, ['pointerup', 'pointercancel', 'focusin']],
      ]
      let calls = 0
      const cb = () => calls++
      for (const [target, types] of events) {
        for (const type of types) {
          target.addEventListener(type, cb, opts)
          target.addEventListener(type, cb, opts)
          target.dispatchEvent(new Event(type))
        }
      }
      const result = [calls, window.geometryHandlers.length]
      if (cleanup === 'abort') controller.abort()
      if (cleanup === 'remove' || cleanup === 'wrongCapture') {
        for (const [target, types] of events) {
          for (const type of types) target.removeEventListener(type, cb, cleanup === 'remove')
        }
      }
      calls = 0
      return [...result, window.geometryHandlers.length, window.fireAfterUnmount(), calls]
    }, mode)
    const left = mode === 'remove' || mode === 'abort' ? 0 : 8
    assert.deepEqual(counts, [8, 8, left, left, left])
  })
}
