import assert from 'node:assert/strict'
import test from 'node:test'
import { engine } from '../fixture-browser.mjs'
import { withWorkspaceFixture } from '../workspace/fixture.mjs'
import { loginWorkspace } from '../workspace/login.mjs'

// Keep the original accessibility scenario and its 8 s timeout. These additional
// orderings make the race deterministic while still using the native key path.
function traceDock() {
  const log = []
  const state = () => {
    const options = [...document.querySelectorAll('.question-choice-group .option')]
    const item = document.activeElement
    const box = item?.getBoundingClientRect()
    const panel = item?.closest('.dialog-body')
    const body = panel?.getBoundingClientRect()
    const { height, offsetTop, scale } = visualViewport
    return {
      selected: options.findIndex((el) => el.getAttribute('aria-pressed') === 'true'),
      focus: options.indexOf(item),
      top: panel?.scrollTop,
      visible:
        !!body &&
        box.top >= Math.max(body.top, offsetTop) - 1 &&
        box.bottom <= Math.min(body.bottom, offsetTop + height) + 1,
      scale,
      height,
      page: scrollY,
      list: document.querySelector('.thread-list')?.scrollTop,
    }
  }
  const record = (event) => log.push([Date.now(), event, state()])
  for (const type of ['resize', 'scroll']) visualViewport.addEventListener(type, () => record(type))
  document.addEventListener(
    'keydown',
    (e) => {
      if (e.key === ' ' || e.key === 'Enter') record('confirm')
    },
    true,
  )
  const listeners = []
  const add = EventTarget.prototype.addEventListener
  EventTarget.prototype.addEventListener = function (type, fn, options) {
    if (
      this === document &&
      type === 'pointerup' &&
      options?.capture &&
      options?.signal &&
      document.querySelector('.interaction-window-stack')
    ) {
      listeners.push(options.signal)
      options.signal.addEventListener('abort', () => record('released'), { once: true })
    }
    return add.call(this, type, fn, options)
  }
  window.dockTrace = {
    log,
    state,
    listeners,
    manual() {
      document.querySelector('.dialog-body').scrollTop = 0
      record('manual')
    },
  }
}

async function race(ctx, nativeZoom) {
  const { page, controls, windowWrites } = ctx
  page.setDefaultTimeout(8000)
  const errors = []
  const requests = []
  page.on('pageerror', (error) => errors.push(error.name))
  for (const event of ['request', 'response'])
    page.on(event, (value) => {
      if (new URL(value.url()).pathname.endsWith('/interactions/same-request/responses')) {
        requests.push([Date.now(), event, event === 'request' ? value.method() : value.status()])
      }
    })
  await page.addInitScript(traceDock)
  const options = Array.from({ length: 12 }, (_, index) => ({
    label: '选项 ' + index,
    description: '长说明需要折行，以便检查键盘导航和滚动位置。'.repeat(8),
  }))
  controls.windowFixtures = {
    east: [],
    west: [
      {
        key: 'same-request',
        method: 'item/tool/requestUserInput',
        title: '选择方案',
        submitted: false,
        reason: '',
        options: [],
        questions: [{ id: 'choice', header: '选择', question: '请选择方案', isOther: false, options }],
      },
    ],
  }
  await loginWorkspace(ctx)
  const stack = page.locator('.interaction-window-stack')
  await stack.getByRole('button', { name: '查看', exact: true }).click()
  const choices = stack.locator('.question-choice-group .option')
  assert.equal(await choices.count(), 12)
  await choices.first().focus()
  const scroll = () => page.evaluate(() => [scrollY, document.querySelector('.thread-list').scrollTop])
  const initial = await scroll()
  const visible = (index) =>
    page.waitForFunction((i) => {
      const { focus, selected, visible } = window.dockTrace.state()
      return focus === i && selected === i && visible
    }, index)
  const frames = () =>
    page.evaluate(() => new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r))))
  try {
    for (let index = 1; index <= 12; index++) {
      await page.keyboard.press('ArrowDown')
      await visible(index % 12)
    }
    await page.keyboard.press('ArrowUp')
    await visible(11)
    if (nativeZoom) {
      const cdp = await page.context().newCDPSession(page)
      try {
        await cdp.send('Emulation.setPageScaleFactor', { pageScaleFactor: 1.25 })
        await page.waitForFunction(() => visualViewport.scale > 1.2)
        await frames()
        await visible(11)
        // Scroll after the native viewport event but before the queued layout frame.
        await page.evaluate(() => {
          visualViewport.addEventListener('resize', function restored() {
            if (visualViewport.scale !== 1) return
            visualViewport.removeEventListener('resize', restored)
            window.dockTrace.manual()
          })
        })
        await cdp.send('Emulation.setPageScaleFactor', { pageScaleFactor: 1 })
        await page.waitForFunction(() => window.dockTrace.log.some(([, step]) => step === 'manual'))
      } finally {
        await cdp.detach()
      }
    } else {
      await page.evaluate(() => {
        window.dockTrace.manual()
        visualViewport.dispatchEvent(new Event('resize'))
      })
    }
    await frames()
    const before = await page.evaluate(() => window.dockTrace.state())
    assert.deepEqual(await scroll(), initial)
    await page.keyboard.press('Space')
    await visible(11)
    assert.deepEqual([before.selected, before.focus, before.visible], [11, 11, false])
    assert.equal(windowWrites.length, 0)
    assert.deepEqual(requests, [])
    assert.deepEqual(await scroll(), initial)
    await Promise.all([
      page.waitForResponse('**/interactions/same-request/responses'),
      page.keyboard.press('Space'),
    ])
    await stack.waitFor({ state: 'detached' })
    assert.equal(windowWrites.length, 1)
    assert.deepEqual(windowWrites[0].body.answers, { choice: ['选项 11'] })
    assert.deepEqual(
      requests.map(([, event]) => event),
      ['request', 'response'],
    )
    const released = await page.evaluate(() => window.dockTrace.listeners.map((signal) => signal.aborted))
    assert.ok(released.length > 0 && released.every(Boolean))
    assert.deepEqual(errors, [])
  } finally {
    console.log(
      JSON.stringify({
        engine,
        nativeZoom,
        requests,
        errors,
        writes: windowWrites.length,
        selected: windowWrites.map((w) => w.body.answers.choice),
        events: await page.evaluate(() => window.dockTrace.log),
      }),
    )
  }
}

for (const nativeZoom of engine === 'chromium' ? [true, false] : [false]) {
  test(
    'FE13.11 first Space only reveals the scrolled-away option after ' +
      (nativeZoom ? 'restoring 125% zoom' : 'a delayed visual resize'),
    () => withWorkspaceFixture((ctx) => race(ctx, nativeZoom), { viewport: { width: 844, height: 390 } }),
  )
}
