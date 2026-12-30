import assert from 'node:assert/strict'
import test from 'node:test'
import { setTimeout as delay } from 'node:timers/promises'
import { engine } from '../fixture-browser.mjs'
import { commonSessionActions } from '../session-inspection.mjs'
import { button, draft, phone, prepare } from '../tasks/review/workspace.mjs'
import { withWorkspaceFixture } from '../workspace/fixture.mjs'
import { touchDrag } from '../workspace/touch.mjs'

const native = engine === 'chromium'
const inputKind = native ? 'Chromium touch' : 'DOM touch'

// Pin the same x and distance for controls and content. Check the actual target as well as the layout.
async function observe(panel, selector) {
  const body = panel.querySelector('.dialog-body')
  const controls = 'input,textarea,select,button,label,a,summary,[contenteditable],[role=slider]'
  let previous,
    stable = 0
  for (let i = 0; i < 30 && stable < 3; i++) {
    await new Promise(requestAnimationFrame)
    const boxes = Array.from(panel.querySelectorAll('.dialog-body,h2,' + controls), (el) => {
      const { x, y, width, height } = el.getBoundingClientRect()
      return [x, y, width, height, el.scrollTop]
    })
    const now = JSON.stringify(boxes)
    stable = now === previous && !document.querySelector('[data-swipe]') ? stable + 1 : 0
    previous = now
  }
  if (stable < 3) throw Error('Unsettled plan')
  const expected = selector ? body.querySelector(selector) : null
  const area = body.getBoundingClientRect()
  let y
  if (selector) {
    const box = expected.getBoundingClientRect()
    y = Math.round(box.top + box.height / 2)
  } else {
    const boxes = Array.from(panel.querySelectorAll(controls)).flatMap((el) => [...el.getClientRects()])
    let best = 0
    for (let row = Math.ceil(area.top) + 24; row <= area.bottom - 24; row++) {
      const gaps = boxes.map((r) =>
        Math.hypot(Math.max(0, r.left - 75, 75 - r.right), Math.max(0, r.top - row, row - r.bottom)),
      )
      const margin = Math.min(row - area.top, area.bottom - row, ...gaps)
      if (margin > best) {
        best = margin
        y = row
      }
    }
    if (best < 24) throw Error('No clear plan body at x=75')
  }
  const node = document.elementFromPoint(75, y)
  if (!body.contains(node) || node.closest(controls) !== expected) throw Error('Unexpected start point')
  const trace = { starts: [], moves: 0, ends: [], cancels: 0, preview: false }
  const stop = new AbortController()
  const options = { signal: stop.signal, capture: true, passive: true }
  const listen = (type, fn) => window.addEventListener('touch' + type, fn, options)
  let started
  listen('start', (e) => {
    started = e.timeStamp
    const p = e.touches[0]
    const hit = body.contains(e.target) && e.target.closest(controls) === expected
    trace.starts.push({ trusted: e.isTrusted, fingers: e.touches.length, x: p.clientX, y: p.clientY, hit })
  })
  listen('move', () => trace.moves++)
  listen('cancel', () => trace.cancels++)
  listen('end', (e) => {
    const slow = 170 / (e.timeStamp - started) <= 0.55
    trace.ends.push({ x: e.changedTouches[0].clientX, slow })
  })
  const observer = new MutationObserver((changes) => {
    trace.preview ||= changes.some((c) => c.oldValue === 'task' || c.target.dataset.swipe === 'task')
  })
  observer.observe(document, {
    subtree: true,
    attributes: true,
    attributeOldValue: true,
    attributeFilter: ['data-swipe'],
  })
  return { node, y, stop, observer, trace }
}

async function right(plan, cdp, selector) {
  const hit = await plan.evaluateHandle(observe, selector)
  const y = await hit.evaluate((s) => s.y)
  const send = (type, x) =>
    cdp
      ? cdp.send('Input.dispatchTouchEvent', { type, touchPoints: type === 'touchEnd' ? [] : [{ x, y }] })
      : hit.evaluate(
          ({ node, y }, { type, x }) => {
            const e = new Event(type.toLowerCase(), { bubbles: true, cancelable: true })
            const points = [{ identifier: 3, clientX: x, clientY: y }]
            Object.assign(e, { touches: type === 'touchEnd' ? [] : points, changedTouches: points })
            node.dispatchEvent(e)
          },
          { type, x },
        )
  // W19-658 checks the ordinary distance threshold at 0.55 px/ms or slower.
  await send('touchStart', 75)
  for (let step = 1; step <= 6; step++) {
    await delay(60)
    await send('touchMove', 75 + (170 * step) / 6)
  }
  const moving = await plan.page().locator('[data-swipe=task]').count()
  await send('touchEnd', 245)
  const trace = await hit.evaluate(({ stop, observer, trace }) => {
    stop.abort()
    observer.disconnect()
    return trace
  })
  await hit.dispose()
  assert.deepEqual(trace.starts, [{ trusted: native, fingers: 1, x: 75, y, hit: true }])
  assert.equal(trace.moves, 6)
  assert.deepEqual(trace.ends, [{ x: 245, slow: true }])
  assert.deepEqual([trace.cancels, trace.preview, moving], [0, !selector, selector ? 0 : 1])
}

async function roundTrips(ctx, terminal, personal) {
  const { page, input, ready, plan, menu, header, reads, writes } = await prepare(ctx)
  const cdp = native && (await page.context().newCDPSession(page))
  const transcript = page.locator('.chat .transcript')
  await page.getByText('项目 A 最近消息', { exact: true }).waitFor()
  assert.equal(await button(header, 'SSH 终端').count(), Number(terminal))
  await page.evaluate(() => document.fonts.ready)
  await page.waitForFunction(() => document.querySelector('.chat .transcript')?.scrollTop > 300)
  const requests = []
  page.on('request', (r) => {
    if (r.method() !== 'GET' || new URL(r.url()).pathname.endsWith('/details')) requests.push(r.method())
  })
  // Let the manual scroll save its own reading mark before the first gesture.
  const saved = page.waitForResponse(
    (r) =>
      r.request().method() === 'PATCH' &&
      new URL(r.url()).pathname.endsWith('/targets/east/threads/shared/reading'),
  )
  const top = await transcript.evaluate((el) => {
    el.dispatchEvent(new WheelEvent('wheel', { deltaY: -200 }))
    el.scrollTop -= 200
    el.dispatchEvent(new Event('scroll'))
    return el.scrollTop
  })
  const response = await saved
  assert.ok(response.ok() && (await response.json()).revision === 1)
  assert.deepEqual(requests, ['PATCH'])
  const drag = await touchDrag(page)
  for (const viaMenu of [false, true]) {
    const entry = button(commonSessionActions(menu), '工作计划')
    let original, opener
    if (viaMenu) {
      await button(page, '当前会话更多操作').tap()
      original = await menu.elementHandle()
      opener = await entry.elementHandle()
      await entry.tap()
    } else await drag(transcript, 275, -172)
    await ready.waitFor()
    assert.ok(await button(plan, '创建目标').isEnabled())
    const panel = await plan.elementHandle()
    for (const selector of ['button.plan-mode:enabled', 'summary']) {
      await right(plan, cdp, selector)
      assert.ok((await panel.isVisible()) && (await ready.isVisible()))
    }
    await right(plan, cdp, null)
    await plan.waitFor({ state: 'detached' })
    if (viaMenu) {
      await menu.waitFor()
      assert.ok(await menu.evaluate((el, old) => el === old, original))
      assert.ok(
        await opener.evaluate((el) => el.isConnected && !el.disabled && document.activeElement === el),
      )
      await button(menu, '关闭会话管理').tap()
    }
    assert.equal(await page.locator('.session-menu-dialog').count(), 0)
    assert.ok(await transcript.isVisible())
    assert.ok(Math.abs((await transcript.evaluate((el) => el.scrollTop)) - top) < 3)
    assert.equal(await input.inputValue(), draft)
    assert.deepEqual(reads, viaMenu ? ['plan', 'plan'] : ['plan'])
    assert.deepEqual(requests, viaMenu ? ['PATCH', 'GET', 'GET'] : ['PATCH', 'GET'])
    assert.deepEqual([writes, ctx.commandWrites, ctx.settingsWrites], [[], [], []])
    assert.deepEqual(personal, { revision: 0, settings: null })
  }
  if (cdp) await cdp.detach()
}

for (const terminal of [false, true]) {
  const scenario = inputKind + ', terminal ' + terminal
  test('W07-428 W19-621/636/651/658 plan swipe hit testing and return, ' + scenario, async () => {
    const personal = { revision: 0, settings: null }
    const options = { ...phone, terminal, personal }
    await withWorkspaceFixture((ctx) => roundTrips(ctx, terminal, personal), options)
  })
}
