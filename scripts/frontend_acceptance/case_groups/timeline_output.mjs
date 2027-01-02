import { check } from './check.mjs'

const button = (p, name) => p.getByRole('button', { name, exact: true })
const exact = (p, text) => p.getByText(text, { exact: true })
const reads = (p) => p.evaluate(() => window.reads)
const parts = (p) => p.evaluate(() => window.parts)
const pageAt = (id, offset) => [id, 'output', offset]
export async function pins(p, live) {
  const id = 'W14-032',
    panel = button(p, '执行记录')
  const chat = p.locator('.transcript')
  await p.evaluate(() => {
    window.showExecution.value = true
    window.reader.chat.value.scrollTop = window.reader.chat.value.scrollHeight
  })
  await panel.click()
  await p.locator('.turn-activity').nth(1).waitFor()
  await chat.evaluate((el) => {
    el.focus({ preventScroll: true })
    el.dispatchEvent(new WheelEvent('wheel', { deltaY: -1000 }))
    el.scrollTop = 0
    el.dispatchEvent(new Event('scroll'))
  })
  await exact(p, '阅读行0').waitFor()
  await p.locator('.turn-placeholder').first().waitFor({ state: 'attached' })
  check(
    id,
    [
      await p.evaluate(() => [...window.reader.extraPins.value]),
      await panel.getAttribute('aria-expanded'),
      await live.getAttribute('aria-checked'),
      await p.locator('.turn-activity').count(),
      await exact(p, '阅读行150').count(),
    ],
    [[JSON.stringify(['turn', 'm150'])], 'true', 'true', 2, 1],
  )
}
export async function follow(p, item) {
  const near = 'W14-058',
    far = 'W14-059',
    home = 'W14-060'
  await p.evaluate(
    async (rows) =>
      window.mount('TurnActivity.vue', {
        connected: true,
        inlineOutput: true,
        loadPage: async () => ({ items: [], nextCursor: null }),
        liveItems: rows,
      }),
    Array.from({ length: 16 }, (_, i) => item('cmd' + i, { output: '结果' + i })),
  )
  const region = p.getByRole('region', { name: '执行输出' })
  await exact(region, '结果15').waitFor()
  const scroll = (gap) =>
    region.evaluate((el, gap) => {
      el.scrollTop = el.scrollHeight - el.clientHeight - gap
      return [el.scrollHeight - el.clientHeight - el.scrollTop, el.scrollTop]
    }, gap)
  const append = async (n) => {
    await p.evaluate(
      (row) => {
        window.props.liveItems = [row]
      },
      item('cmd' + n, { output: '结果' + n }),
    )
    await exact(region, '结果' + n).waitFor()
    // Firefox's native end can be fractional even though both heights are
    // integers. Still require the exact end after a 16 px near-bottom append.
    return region.evaluate((el) => [
      (el.scrollTopMax ?? el.scrollHeight - el.clientHeight) - el.scrollTop,
      el.scrollTop,
    ])
  }
  const [smallGap, before] = await scroll(16)
  const [end, after] = await append(16)
  check(near, [smallGap, end, after > before], [16, 0, true])
  const [gap, top] = await scroll(17)
  const [delta, stable] = await append(17)
  check(far, [gap, delta > gap, stable, await region.locator('.tool-item').count()], [17, true, top, 18])
  const y = await p.evaluate(() => window.scrollY)
  await region.press('Home')
  await p.waitForFunction(() => document.querySelector('.activity-scroll').scrollTop === 0)
  for (const height of [600, 1000]) {
    await p.setViewportSize({ width: 900, height })
    check(
      home,
      await region.evaluate((el) => [
        el === document.activeElement,
        el.getBoundingClientRect().height,
        el.scrollHeight > el.clientHeight,
        el.scrollTop,
        window.scrollY,
      ]),
      [true, Math.min(320, height * 0.36), true, 0, y],
    )
  }
}
export async function eligible(p) {
  const id = 'W14-061',
    auto = 'W14-062'
  const rows = await reads(p)
  check(id, [rows.map((row) => row[0]), await exact(p, '片段').count()], [['bad', 'good', 'good'], 3])
  check(
    auto,
    [rows, await exact(p, '完整输出good').count(), await p.evaluate(() => window.maxReads)],
    [[pageAt('bad', 0), pageAt('good', 0), pageAt('good', 2)], 1, 1],
  )
}
export async function completed(p) {
  const id = 'W14-061',
    auto = 'W14-062'
  const rows = await reads(p)
  check(
    id,
    rows.map((row) => row[0]),
    ['bad', 'good', 'good', 'exec', 'exec'],
  )
  check(
    auto,
    [rows.slice(3), await p.evaluate(() => window.activeReads), await exact(p, '完整输出exec').count()],
    [[pageAt('exec', 0), pageAt('exec', 2)], 0, 1],
  )
}
export async function retained(p, item, preview, patch) {
  const id = 'W14-064'
  await patch(p, { liveItems: [item('good', { ...preview, output: '新快照短行' })] })
  await p.evaluate(() => window.Vue.nextTick())
  check(
    id,
    [
      (await reads(p)).filter(([id]) => id === 'good'),
      await exact(p, '新快照短行').count(),
      await exact(p, '完整输出good').count(),
    ],
    [[pageAt('good', 0), pageAt('good', 2)], 0, 1],
  )
}
export async function aborted(p) {
  const id = 'W14-067'
  check(
    id,
    [
      await p.evaluate(() => window.waiters.map((r) => r.signal.aborted)),
      await exact(p, '新结果').count(),
      await exact(p, '过期结果').count(),
    ],
    [[true, false], 1, 0],
  )
}
export async function segments(p, item) {
  const first = 'W14-070',
    next = 'W14-073',
    label = 'W14-074',
    stalled = 'W14-076',
    retry = 'W14-077',
    cancel = 'W14-078'
  const row = item('cmd', { truncatedOutput: true, output: '片段' })
  await p.evaluate(async (record) => {
    window.parts = []
    window.startPanel = () =>
      window.mount('TurnActivity.vue', {
        connected: true,
        historical: true,
        loadPage: async () => ({ items: [record], nextCursor: null }),
        loadContent: async (id, field, offset, signal) => {
          window.parts.push([id, field, offset])
          if (window.hold)
            return new Promise((resolve, reject) => (window.waiting = { resolve, reject, signal }))
          if (window.after) return { text: '重新打开', nextOffset: null }
          if (offset === 4 && window.parts.length === 5) return { text: '停滞', nextOffset: offset }
          return { text: String(offset), nextOffset: offset < 5 ? offset + 1 : null }
        },
      })
    await window.startPanel()
  }, row)
  const full = button(p, '查看完整输出'),
    more = button(p, '查看下一段输出'),
    error = exact(p, '完整输出读取失败。输出分页位置未推进。')
  await full.waitFor()
  check(first, await parts(p), [])
  await full.tap()
  await more.waitFor()
  check(
    first,
    [await parts(p), await exact(p, '0123').count(), await full.count()],
    [[0, 1, 2, 3].map((n) => pageAt('cmd', n)), 1, 0],
  )
  await more.tap()
  await error.waitFor()
  check(
    stalled,
    [
      (await parts(p)).at(-1),
      await exact(p, '0123').count(),
      await exact(p, '停滞').count(),
      await more.isEnabled(),
    ],
    [pageAt('cmd', 4), 1, 0, true],
  )
  await more.tap()
  await exact(p, '45').waitFor()
  check(retry, [(await parts(p)).slice(4), await error.count()], [[4, 4, 5].map((n) => pageAt('cmd', n)), 0])
  check(
    next,
    [await exact(p, '0123').count(), await exact(p, '45').count(), await more.count(), await full.count()],
    [0, 1, 0, 0],
  )
  check(
    label,
    [await exact(p, '仅显示当前分段，从偏移 4 开始。').isVisible(), (await parts(p)).at(-2)[2]],
    [true, 4],
  )
  for (const reject of [false, true]) {
    await p.evaluate(() => {
      window.hold = true
      window.waiting = null
      return window.startPanel()
    })
    await full.tap()
    await p.waitForFunction(() => !!window.waiting)
    check(cancel, await p.evaluate(() => window.waiting.signal.aborted), false)
    await p.evaluate(() => {
      window.hold = false
      window.after = true
      return window.startPanel()
    })
    await full.tap()
    await exact(p, '重新打开').waitFor()
    await p.evaluate(
      (reject) =>
        reject
          ? window.waiting.reject(new Error('过期失败'))
          : window.waiting.resolve({ text: '过期成功', nextOffset: null }),
      reject,
    )
    check(
      cancel,
      [
        await p.evaluate(() => window.waiting.signal.aborted),
        await exact(p, '重新打开').count(),
        await p.getByText(/过期|完整输出读取失败/).count(),
      ],
      [true, 1, 0],
    )
  }
}
const worked = (result) => result.locator('span').first().textContent()
export async function duration(p, patch, complete, result) {
  const marker = 'W14-151',
    hour = 'W14-154',
    min = 'W14-155',
    sec = 'W14-156'
  const time = result.locator('time')
  check(
    marker,
    [
      await time.getAttribute('datetime'),
      await time.textContent(),
      await result.getAttribute('title').then((title) => title.includes('2020')),
    ],
    ['2020-01-02T09:01:00.000Z', '09:01', true],
  )
  check(hour, await worked(result), 'Worked for 1h 0m 32s')
  await patch(p, { turn: { ...complete, durationMs: 61999 } })
  check(min, await worked(result), 'Worked for 1m 1s')
  await patch(p, { turn: { ...complete, durationMs: 59999 } })
  check(sec, await worked(result), 'Worked for 59s')
}
export async function zero(result) {
  const id = 'W14-157'
  check(id, await worked(result), 'Worked for 0s')
}
export async function invalid(result, fields) {
  const id = fields.status ? 'W14-158' : 'W14-159'
  check(id, [await result.count(), await result.locator('time').count()], [0, 0])
}
