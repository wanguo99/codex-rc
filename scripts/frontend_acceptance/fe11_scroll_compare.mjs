import assert from 'node:assert/strict'
import test from 'node:test'
import { engine, launchFixtureBrowser } from '../../frontend/tests/fixture-browser.mjs'
test('native scroll chain control ' + engine, async (t) => {
  const b = await launchFixtureBrowser()
  t.after(() => b.close())
  const observed = []
  for (const fixture of ['fixed', 'nested']) {
    for (const behavior of ['auto', 'contain', 'none']) {
      const page = await b.newPage({ viewport: { width: 1024, height: 760 } })
      await page.setContent(`<!DOCTYPE html><meta charset="utf-8"><style>*{margin:0}body{height:4000px}
    #outer{position:fixed;left:0;top:0;overflow:auto;width:800px;height:600px}
    #pad{height:3000px}#frame{position:${fixture === 'fixed' ? 'fixed' : 'relative'};left:80px;top:${fixture === 'fixed' ? 80 : 380}px}
    #inner{overflow:auto;width:350px;height:300px;overscroll-behavior:${behavior}}
    p{height:4000px;background:#abb}</style>
    <div id="outer"><div id="pad"><div id="frame"><div id="inner"><p></p></div></div></div></div>`)
      const target = page.locator('#inner')
      await target.evaluate((el) => {
        el.addEventListener(
          'wheel',
          (e) => {
            el.dataset.event = [e.deltaY, e.isTrusted, e.defaultPrevented].join('/')
          },
          { passive: false },
        )
        document.scrollingElement.scrollTop = 300
        document.querySelector('#outer').scrollTop = 300
        el.scrollTop = el.scrollHeight
      })
      await page.waitForTimeout(300)
      await target.hover()
      const inside = await target.evaluate((el) => {
        const { x, y, width, height } = el.getBoundingClientRect()
        document.addEventListener(
          'wheel',
          (event) => {
            document.documentElement.dataset.trace = JSON.stringify([
              event.target.tagName,
              event.target.closest('#inner') != null,
              event.deltaY,
              event.clientX,
              event.clientY,
            ])
          },
          { passive: true, once: true, capture: true },
        )
        return [el.contains(document.elementFromPoint(x + width / 2, y + height / 2)), x, y, width, height]
      })
      assert.equal(inside[0], true)
      const state = () =>
        target.evaluate((el) => [
          document.scrollingElement.scrollTop,
          document.querySelector('#outer').scrollTop,
          el.scrollTop,
          getComputedStyle(el).overscrollBehaviorY,
          el.dataset.event,
        ])
      const last = await state()
      await page.mouse.wheel(0, 240)
      await page.waitForTimeout(280)
      const after = await state()
      assert.deepEqual(last.slice(0, 4), [300, 300, 3700, behavior])
      assert.equal(after[3], behavior)
      if (!after[4])
        console.log(
          JSON.stringify({
            fixture,
            behavior,
            last,
            inside,
            after,
            trace: await page.locator('html').getAttribute('data-trace'),
          }),
        )
      assert.equal(after[4], '240/true/false')
      observed.push([fixture, behavior, ...after.slice(0, 2)])
      console.log(JSON.stringify({ fixture, behavior, last, after }))
      await page.close()
    }
  }
  assert.deepEqual(observed, [
    ['fixed', 'auto', 540, 300],
    ['fixed', 'contain', 300, 300],
    ['fixed', 'none', 300, 300],
    ['nested', 'auto', 300, 540],
    ['nested', 'contain', 300, 300],
    ['nested', 'none', 300, 300],
  ])
})
