// Run from the private 019 workspace fixture tree against immutable dist files.
import { withWorkspaceFixture } from './workspace/fixture.mjs'
import { loginWorkspace } from './workspace/login.mjs'
import { sendLiveFrame } from './live-transcript.mjs'
import { engine } from './fixture-browser.mjs'
import { performance } from 'node:perf_hooks'

const [mode, w, h, channel] = process.argv.slice(2)
const width = Number(w),
  height = Number(h)
const touch = channel === 'touch'
const finger = touch && engine === 'chromium'
const result = {
  engine,
  mode,
  width,
  height,
  touch,
  finger,
  passed: false,
  phase: 'init',
  checks: [],
  errors: 0,
}
function check(key, valid) {
  if (!valid) {
    result.phase = key
    throw Error('criterion')
  }
  result.checks.push(key)
}
const frames = (page) =>
  page.evaluate(() => new Promise((ok) => requestAnimationFrame(() => requestAnimationFrame(ok))))
async function shape(locator) {
  return locator.evaluate((el) => {
    const r = el.getBoundingClientRect()
    const x = r.left + r.width / 2
    const hit = [r.top + 3, r.top + r.height / 2, r.bottom - 3].map((y) =>
      el.contains(document.elementFromPoint(x, y)),
    )
    return { x: r.left, y: r.top, w: r.width, h: r.height, hit }
  })
}
const reaches = (r) => r.h >= 40 && r.w > 0 && r.hit.every(Boolean)
async function run(ctx) {
  const { page, controls } = ctx
  page.setDefaultTimeout(5000)
  result.browser = page.context().browser().version()
  page.on('pageerror', () => result.errors++)
  const act = (locator) => (touch ? locator.tap() : locator.click())
  const chat = page.locator('.chat .transcript')
  const banner = page.locator('.interaction-window-stack .interaction-banner')
  const wrap = page.locator('.transcript-wrap')
  const slider = page.getByRole('slider', { name: '当前回复阅读进度', includeHidden: true })
  const start = page.getByRole('button', { name: '跳到回复开头', includeHidden: true })
  const latest = page.getByRole('button', { name: '跳到最新消息', includeHidden: true })
  const reply = chat.locator('.message.agent').filter({ hasText: '进度抽查首句' })
  const measure = async () => {
    await frames(page)
    const area = await chat.boundingBox()
    const body = await reply.boundingBox()
    const value = Number(await slider.getAttribute('aria-valuenow'))
    const percent = (100 * (area.y + 8 - body.y)) / (body.height - area.height + 16)
    return { value, measured: Math.round(percent * 100) / 100 }
  }
  const scroll = async (delta) => {
    await chat.dispatchEvent(touch ? 'touchmove' : 'wheel')
    await chat.evaluate((el, n) => (el.scrollTop -= n), delta)
    await frames(page)
  }
  const history = []
  const endpoint = ctx.origin + ctx.api + '/targets/east/threads/shared/transcript'
  page.on('request', (request) => {
    if (request.method() === 'GET' && request.url().startsWith(endpoint)) {
      history.push({ request, cursor: new URL(request.url()).searchParams.has('cursor') })
    }
  })
  page.on('response', (response) => {
    const item = history.find((r) => r.request === response.request())
    if (item) item.status = response.status()
  })
  try {
    result.phase = 'setup'
    await loginWorkspace(ctx)
    await act(ctx.sessionRow('项目 A').locator('.thread-row'))
    await controls.waitForLiveSelection('east', 'shared')
    await chat.getByText('项目 A 最近消息', { exact: true }).waitFor()
    await banner.waitFor()
    sendLiveFrame(controls, true, [
      {
        id: 'turn',
        status: 'inProgress',
        items: [
          {
            id: 'reply-test',
            type: 'agentMessage',
            status: 'inProgress',
            text: '进度抽查首句' + '\n\n独立测量'.repeat(80),
          },
        ],
      },
    ])
    await reply.waitFor()
    await page.evaluate(() => document.fonts.ready)
    await page.waitForFunction(() => {
      const el = document.querySelector('.chat .transcript')
      return el.scrollTop > 400 && el.scrollHeight - el.scrollTop - el.clientHeight <= 1
    })
    result.phase = 'show'
    await scroll(300)
    await slider.waitFor({ state: 'attached' })
    await latest.waitFor({ state: 'attached' })
    await start.waitFor({ state: 'attached' })
    result.pane = await wrap.evaluate((el) => el.clientHeight)
    result.start = await shape(start)
    result.latest = await shape(latest)
    result.slider = await shape(slider)
    result.banner = await shape(banner)
    check('noOverlap', reaches(result.start) && reaches(result.latest))
    check('usableTrack', reaches(result.slider))
    const baseline = history.length
    if (mode === 'late') {
      result.phase = 'unseen'
      const update = (item) =>
        sendLiveFrame(controls, false, [
          {
            id: 'turn',
            status: 'inProgress',
            items: [{ id: 'another', type: 'agentMessage', status: 'inProgress', ...item }],
          },
        ])
      const anchor = () => chat.evaluate((el) => el.scrollTop)
      result.beforeUnseen = await anchor()
      update({ text: '另一条新回复' })
      await chat.getByText('另一条新回复', { exact: true }).waitFor()
      await frames(page)
      result.afterUnseen = await anchor()
      check(
        'unseen',
        /(?:^|\s)1 条新消息$/.test(await latest.innerText()) &&
          Math.abs(result.afterUnseen - result.beforeUnseen) <= 1,
      )
      result.phase = 'beforeResponse'
      const gate = Promise.withResolvers()
      let blocked = null
      await page.route(
        '**/targets/east/threads/shared/transcript*',
        async (route) => {
          blocked = route.request()
          await gate.promise
          await route.fallback()
        },
        { times: 1 },
      )
      result.preReads = history.length - baseline
      const bottom = () => chat.evaluate((el) => el.scrollHeight - el.clientHeight - el.scrollTop)
      try {
        await act(latest)
        await page.locator('.chat .transcript.follow-latest').waitFor()
        await latest.waitFor({ state: 'detached' })
        await frames(page)
        result.beforeResponse = await bottom()
        check(
          'beforeResponse',
          history.length === baseline + 1 &&
            history.at(-1).request === blocked &&
            !history.at(-1).cursor &&
            !history.at(-1).status &&
            result.preReads === 0 &&
            Math.abs(result.beforeResponse) <= 1,
        )
        result.phase = 'unreadCleared'
        await scroll(300)
        await latest.waitFor()
        check('unreadCleared', (await latest.innerText()).endsWith('最新') && (await bottom()) >= 299)
        result.away = await anchor()
      } finally {
        gate.resolve()
      }
      result.phase = 'lateReply'
      const response = await blocked.response()
      await response.finished()
      update({ delta: '继续' })
      await chat.getByText('另一条新回复继续', { exact: true }).waitFor()
      await frames(page)
      result.afterReply = await anchor()
      result.postReads = history.length - baseline
      check(
        'lateReply',
        result.postReads === 1 &&
          history.at(-1).status === 200 &&
          Math.abs(result.afterReply - result.away) <= 1 &&
          (await bottom()) >= 299 &&
          (await latest.innerText()).endsWith('最新') &&
          (await page.locator('.chat .transcript.follow-latest').count()) === 0,
      )
    } else if (mode === 'limits' || mode === 'boundary') {
      result.phase = 'limits'
      result.limits = []
      for (const goal of mode === 'limits' ? [89, 90] : [89, 90, 91]) {
        for (let step = 0; step < 4; step++) {
          const actual = await wrap.evaluate((el) => el.clientHeight)
          if (actual === goal) break
          await page.setViewportSize({ width, height: page.viewportSize().height + goal - actual })
          await frames(page)
        }
        await scroll(34)
        const pane = await wrap.evaluate((el) => el.clientHeight)
        const display = await page
          .locator('.transcript-jumps')
          .evaluate((el) => getComputedStyle(el).display !== 'none')
        const shown = await Promise.all([start, latest, slider].map((locator) => locator.isVisible()))
        const cssHeight = await wrap.evaluate((el) => {
          const style = getComputedStyle(el)
          const inset = ['borderTopWidth', 'paddingTop', 'borderBottomWidth', 'paddingBottom'].reduce(
            (value, key) => value + parseFloat(style[key]),
            0,
          )
          return el.getBoundingClientRect().height - inset
        })
        result.limits.push({ pane, display, shown, cssHeight })
        const visible = mode === 'limits' ? goal === 90 : cssHeight >= 90
        check('height' + goal, pane === goal && display === visible && shown.every((b) => b === visible))
      }
    } else if (mode === 'idle') {
      result.phase = 'idle'
      const t = performance.now()
      await scroll(65)
      await latest.waitFor({ state: 'hidden', timeout: 3300 })
      result.idleMs = Math.round(performance.now() - t)
      check('idle', result.idleMs >= 2000 && (await start.isHidden()) && (await slider.isHidden()))
      await scroll(65)
      check('return', (await start.isVisible()) && (await latest.isVisible()) && (await slider.isVisible()))
      await slider.focus()
      await page.waitForFunction(
        (t) => performance.now() - t >= 2200,
        await page.evaluate(() => performance.now()),
      )
      check(
        'focusRetained',
        (await slider.isVisible()) && (await latest.isVisible()) && (await start.isVisible()),
      )
    } else {
      const box = result.slider
      const x = Math.round(box.x + box.w / 2)
      const y = Math.round(box.y + 7 + (box.h - 14) * 0.25)
      if (mode !== 'immediate') {
        result.phase = 'point'
        if (!touch) {
          const before = await measure()
          await page.mouse.click(x, y, { button: 'right' })
          const after = await measure()
          check(
            'secondaryIgnored',
            before.value === after.value && Math.abs(before.measured - after.measured) < 1,
          )
        }
        if (touch) await page.touchscreen.tap(x, y)
        else await page.mouse.click(x, y)
        const expected = ((y - box.y - 7) * 100) / (box.h - 14)
        result.point = await measure()
        result.point.expected = Math.round(expected * 100) / 100
        check(
          touch ? 'tap' : 'point',
          Math.abs(result.point.value - expected) < 2 && Math.abs(result.point.measured - expected) < 2,
        )
      }
      result.phase = 'drag'
      await slider.evaluate((el) => {
        const seen = (window.__layoutEvents = [])
        for (const name of ['gotpointercapture', 'lostpointercapture'])
          el.addEventListener(name, (event) => seen.push([name, event.pointerType]))
      })
      const y0 = box.y + box.h - 8,
        middle = box.y + box.h / 2
      const cdp = finger ? await page.context().newCDPSession(page) : null
      if (cdp) {
        await cdp.send('Input.dispatchTouchEvent', { type: 'touchStart', touchPoints: [{ x, y: y0 }] })
        await cdp.send('Input.dispatchTouchEvent', { type: 'touchMove', touchPoints: [{ x, y: middle }] })
      } else {
        await page.mouse.move(x, y0)
        await page.mouse.down()
        await page.mouse.move(x, middle, { steps: 8 })
      }
      try {
        await slider.locator('output').waitFor()
        result.drag = await measure()
        const output = await slider.locator('output').innerText()
        check(
          finger ? 'touchDrag' : 'mouseDrag',
          Math.abs(result.drag.value - 50) < 2 &&
            Math.abs(result.drag.measured - 50) < 2 &&
            output === result.drag.value + '%',
        )
      } finally {
        if (cdp) {
          await cdp.send('Input.dispatchTouchEvent', { type: 'touchEnd', touchPoints: [] })
          await cdp.detach()
        } else await page.mouse.up()
      }
      result.phase = 'release'
      await frames(page)
      const events = await page.evaluate(() => window.__layoutEvents)
      result.capture = events.filter(
        (e) => e[0] === 'gotpointercapture' && e[1] === (finger ? 'touch' : 'mouse'),
      ).length
      result.loss = events.filter(
        (e) => e[0] === 'lostpointercapture' && e[1] === (finger ? 'touch' : 'mouse'),
      ).length
      check(
        'released',
        result.capture === 1 && result.loss === 1 && (await slider.locator('output').isHidden()),
      )
      if (mode !== 'immediate') {
        result.phase = 'keys'
        const focus = async () => ({
          active: await slider.evaluate((el) => document.activeElement === el),
          visible: await slider.evaluate((el) => el.matches(':focus-visible')),
          output: await slider.locator('output').isVisible(),
        })
        await slider.press('ArrowUp')
        result.arrow = await measure()
        result.direct = await focus()
        if (mode === 'tab') {
          check('directSeek', result.arrow.measured < result.drag.measured && result.direct.active)
          result.phase = 'tab'
          await start.focus()
          await page.keyboard.press('Tab')
          result.tab = await focus()
          check('tab', result.tab.active && result.tab.visible && result.tab.output)
          await page.keyboard.press('ArrowUp')
          result.second = await measure()
          check(
            'keyboard',
            result.second.measured < result.arrow.measured &&
              result.second.value < result.arrow.value &&
              (await slider.locator('output').isVisible()),
          )
        } else {
          check('keyboard', result.arrow.measured < result.drag.measured && result.direct.output)
        }
      }
      result.phase = 'jumpStart'
      check('startHit', reaches(await shape(start)))
      if (mode === 'immediate') {
        await start.evaluate((button) => {
          const events = (window.__startEvents = [])
          for (const name of [
            'pointerdown',
            'pointerup',
            'pointercancel',
            'click',
            'touchstart',
            'touchend',
          ]) {
            document.addEventListener(
              name,
              (e) => {
                const point = e.changedTouches?.[0] ?? e
                events.push([
                  e.type,
                  e.isTrusted,
                  button.contains(e.target),
                  button.contains(document.elementFromPoint(point.clientX, point.clientY)),
                ])
              },
              { capture: true, once: true },
            )
          }
        })
      }
      await act(start)
      try {
        await start.waitFor({ state: 'detached' })
      } finally {
        if (mode === 'immediate') result.startEvents = await page.evaluate(() => window.__startEvents)
      }
      const body = await reply.boundingBox(),
        area = await chat.boundingBox()
      check('atStart', Math.abs(body.y - area.y - 8) < 2)
      result.phase = 'jumpLatest'
      check('latestHit', reaches(await shape(latest)))
      result.preReads = history.length - baseline
      await act(latest)
      await page.locator('.chat .transcript.follow-latest').waitFor()
      await latest.waitFor({ state: 'detached' })
      await page.waitForFunction(() => {
        const pane = document.querySelector('.chat .transcript')
        return pane.scrollHeight - pane.clientHeight - pane.scrollTop <= 1
      })
      await frames(page)
      result.postReads = history.length - baseline - result.preReads
      check(
        'follow',
        result.preReads === 0 &&
          result.postReads === 1 &&
          history.at(-1).status === 200 &&
          !history.at(-1).cursor,
      )
    }
    check('banner', await banner.isVisible())
  } finally {
    result.writes = [ctx.interactionWrites, ctx.windowWrites, ctx.commandWrites, ctx.lifecycleWrites].map(
      (v) => v.length,
    )
    result.replies = history.map((h) => [h.cursor, h.status ?? null])
  }
  check('noMutation', result.writes.every((n) => n === 0) && !result.errors)
  result.phase = 'complete'
  result.passed = true
}
try {
  await withWorkspaceFixture(run, { hasTouch: touch, viewport: { width, height } })
} catch (error) {
  result.passed = false
  result.reason =
    error.name === 'TimeoutError' ? 'timeout' : error.message === 'criterion' ? 'criterion' : 'fixture'
  process.exitCode = 1
}
console.log(JSON.stringify(result))
