import { check } from './check.mjs'

const frames = (p) =>
  p.evaluate(() => new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r))))
export async function intents(p, counts) {
  const wheel = 'W12-113',
    pointer = 'W12-114',
    touch = 'W12-115'
  const keys = ['W12-116', 'W12-117', 'W12-118', 'W12-119', 'W12-120', 'W12-121', 'W12-122']
  for (const [i, id] of keys.entries()) {
    check(id, [counts[i], ...counts.slice(7, 10)], [1, 0, 0, 0])
  }
  const results = await p.evaluate(() => {
    const r = window.reader,
      v = r.chat.value
    const probe = (event, target) => {
      r.followReply()
      const start = window.records.length
      target.dispatchEvent(event)
      v.scrollTop -= 138
      v.dispatchEvent(new Event('scroll'))
      r.flushPosition()
      return [event.defaultPrevented, window.records.length - start]
    }
    const opts = { cancelable: true, bubbles: true }
    return [
      probe(new WheelEvent('wheel', opts), v),
      probe(new PointerEvent('pointerdown', opts), v),
      probe(new PointerEvent('pointerdown', opts), v.querySelector('.message')),
      probe(new TouchEvent('touchmove', opts), v),
    ]
  })
  check(wheel, [counts[10], results[0]], [1, [false, 1]])
  check(pointer, [counts[12], results[1], results[2]], [1, [false, 1], [false, 0]])
  check(touch, [counts[11], results[3]], [1, [false, 1]])
}
export async function native(chat, key, after, before) {
  const [id, delta] = {
    ArrowUp: ['W12-116', -1],
    ArrowDown: ['W12-117', 1],
    PageUp: ['W12-118', -1],
    PageDown: ['W12-119', 1],
    Home: ['W12-120', -1],
    End: ['W12-121', 1],
    Space: ['W12-122', 1],
  }[key]
  check(
    id,
    [Math.sign(after[0] - before), await chat.evaluate((el) => el === document.activeElement), after[2]],
    [delta, true, key === 'End'],
  )
}
export async function follow(p, chat) {
  const mode = 'W12-123',
    growth = 'W12-124',
    centered = 'W12-129',
    fixed = 'W12-130'
  const states = await chat.evaluate((el) =>
    [40, 39, 100, 0].map((distance) => {
      el.dispatchEvent(new WheelEvent('wheel'))
      el.scrollTop = el.scrollHeight - el.clientHeight - distance
      el.dispatchEvent(new Event('scroll'))
      return window.reader.following.value
    }),
  )
  check(mode, states, [false, true, false, true])
  const result = await chat.evaluate(async (el) => {
    const r = window.reader,
      wait = () => new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve)))
    const emit = (i) =>
      r.acceptLive({
        scope: window.scope,
        reset: true,
        turns: [
          {
            id: 'turn',
            status: 'completed',
            items: [{ id: 'extra' + i, type: 'agentMessage', text: '追加阅读行' + i }],
          },
        ],
      })
    emit(1)
    await wait()
    const bottom = el.scrollHeight - el.clientHeight - el.scrollTop
    el.dispatchEvent(new WheelEvent('wheel'))
    el.scrollTop -= 230
    el.dispatchEvent(new Event('scroll'))
    const top = el.scrollTop
    emit(2)
    await wait()
    return [
      Math.abs(bottom) < 2,
      top === el.scrollTop,
      r.following.value,
      el.innerText.includes('追加阅读行2'),
    ]
  })
  check(growth, result, [true, true, false, true])
  const moves = await chat.evaluate((el) => {
    const r = window.reader,
      target = el.querySelectorAll('.message')[6]
    const before = window.records.length
    r.positionNode(target)
    r.flushPosition()
    const box = el.getBoundingClientRect(),
      rect = target.getBoundingClientRect()
    const center = Math.abs(rect.top - box.top - (box.height - rect.height) / 2)
    const after = window.records.length
    r.positionNode(target, box.top + 35)
    el.dispatchEvent(new Event('scroll'))
    r.flushPosition()
    return [
      after - before,
      center < 1,
      window.records.length - after,
      Math.abs(target.getBoundingClientRect().top - box.top - 35) < 1,
      r.following.value,
    ]
  })
  check(centered, moves.slice(0, 2), [1, true])
  check(fixed, moves.slice(2), [0, true, false])
}
export async function arrow(key, slider, before) {
  const [id, diff] = {
    ArrowUp: ['W12-134', -1],
    ArrowLeft: ['W12-135', -1],
    ArrowDown: ['W12-136', 1],
    ArrowRight: ['W12-137', 1],
  }[key]
  check(
    id,
    [
      Number(await slider.getAttribute('aria-valuenow')) - before,
      await slider.getAttribute('aria-valuetext'),
    ],
    [diff, before + diff + '%'],
  )
}
export async function mouse(p, x, y, progress, slider) {
  const id = 'W12-142'
  await p.mouse.move(x, y(0.66))
  await frames(p)
  check(
    id,
    [
      Math.abs((await progress()) - 66) <= 1,
      await slider.evaluate((el) => el.hasPointerCapture(window.trackId)),
    ],
    [true, true],
  )
  await p.mouse.move(x, y(0.32))
  await frames(p)
}
export async function touch(p, slider, box) {
  const id = 'W12-143'
  const x = box.x + box.width / 2,
    y = (k) => box.y + 7 + (box.height - 14) * k
  const progress = async () => Number(await slider.getAttribute('aria-valuenow'))
  check(
    id,
    [Math.abs((await progress()) - 38) <= 1, await p.locator('.transcript-jumps.dragging').count()],
    [true, 0],
  )
  if (p.context().browser()?.browserType().name() !== 'chromium') return
  const session = await p.context().newCDPSession(p)
  try {
    const touch = (type, k) =>
      session.send('Input.dispatchTouchEvent', { type, touchPoints: k ? [{ x, y: y(k), id: 42 }] : [] })
    await touch('touchStart', 0.26)
    await touch('touchMove', 0.63)
    await frames(p)
    check(
      id,
      [Math.abs((await progress()) - 63) <= 1, await p.locator('.transcript-jumps.dragging').count()],
      [true, 1],
    )
    await touch('touchEnd')
    await frames(p)
    check(id, await p.locator('.transcript-jumps.dragging').count(), 0)
  } finally {
    await session.detach()
  }
}
export async function reply(p, chat) {
  const start = 'W12-132',
    resize = 'W12-133'
  await p.locator('.transcript-wrap').evaluate((el) => (el.style.cssText = ''))
  await frames(p)
  await chat.hover()
  await p.mouse.wheel(0, -200)
  const jump = p.getByRole('button', { name: '跳到回复开头', exact: true })
  await jump.click()
  await frames(p)
  const read = () =>
    chat.evaluate((el) => {
      const offset =
        el.querySelector('.message.agent').getBoundingClientRect().top - el.getBoundingClientRect().top
      return [Math.abs(offset - 8) < 2, el.classList.contains('follow-latest')]
    })
  check(start, await read(), [true, false])
  await p.setViewportSize({ width: 625, height: 826 })
  await frames(p)
  check(resize, await read(), [true, false])
  await chat.hover()
  await p.mouse.wheel(0, 450)
  await p.waitForFunction(() => document.querySelector('.transcript')?.scrollTop > 150)
  check(resize, (await read())[0], false)
}

export async function mark(p, saved) {
  const capture = 'W12-206',
    pixel = 'W12-207'
  const first = await p.evaluate(() => {
    const v = window.reader.chat.value,
      top = v.getBoundingClientRect().top
    const node = [...v.querySelectorAll('[data-message-key]')].find(
      (n) => n.getBoundingClientRect().bottom > top,
    )
    return [node.dataset.messageKey, node.getBoundingClientRect().top - top, v.clientWidth]
  })
  check(capture, first, [JSON.stringify([saved.turn, saved.item]), saved.offset, saved.width])
  const drift = await p.evaluate(async () => {
    const r = window.reader,
      v = r.chat.value,
      m = window.marked.value
    await r.load(window.scope, 'open')
    const node = [...v.querySelectorAll('[data-message-key]')].find(
      (n) => n.dataset.messageKey === JSON.stringify([m.turn, m.item]),
    )
    return Math.abs(node.getBoundingClientRect().top - v.getBoundingClientRect().top - m.offset)
  })
  check(pixel, drift < 1, true)
}
export async function stored(p) {
  const id = 'W12-209'
  check(
    id,
    await p.evaluate(() => [
      window.records.length,
      window.records.at(-1)?.turn,
      window.records.at(-1)?.width,
      window.reader.chat.value.clientWidth,
    ]),
    await p.evaluate(() => [
      2,
      'turn',
      window.reader.chat.value.clientWidth,
      window.reader.chat.value.clientWidth,
    ]),
  )
}
export async function cleared(p) {
  const id = 'W12-210'
  check(
    id,
    await p.evaluate(() => [
      window.records.at(-1),
      window.reader.following.value,
      window.records.at(-2)?.turn,
    ]),
    [null, true, 'turn'],
  )
}
export async function observe(p) {
  await p.evaluate(() => {
    window.recoveryCounts = []
    for (const name of ['online', 'codex-rc:read-connection-restored']) {
      window.addEventListener(name, () => window.recoveryCounts.push([name, window.retries.value]), {
        once: true,
      })
    }
  })
}
export async function online(p) {
  const network = 'W12-234',
    verified = 'W12-235'
  const events = await p.evaluate(() => window.recoveryCounts)
  check(network, events[0], ['online', 1])
  check(verified, events[1], ['codex-rc:read-connection-restored', 2])
}
export async function flush(p, action, count) {
  const id = {
    pagehide: 'W12-213',
    visibilitychange: 'W12-214',
    unmount: 'W12-215',
    back: 'W12-216',
    reset: 'W12-217',
  }[action]
  const last = await p.evaluate(() => [
    window.records.length,
    window.records.at(-1).turn,
    window.records.at(-1).item.startsWith('m'),
    window.records.at(-1).pages,
  ])
  check(id, last, [count, 'turn', true, 1])
}
