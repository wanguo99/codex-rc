// The only side channel is a byte counter inside the synthetic SSH fixture.
// It carries no browser data, target identifier, text, operation or credentials.
import { appendFileSync } from 'node:fs'
import { setTimeout as wait } from 'node:timers/promises'
import {
  api,
  mode,
  narrow,
  password,
  origin,
  button,
  login,
  fixture,
  pair,
  check,
} from './registry_fixture.mjs'
import { readerAccess } from './reader_fixture.mjs'
const { select, permit } = readerAccess()
const rust = mode === 'rust',
  turn = 'synthetic-turn',
  latest = 'new-observation'
const ready = (page) =>
  page.evaluate(() => new Promise((ok) => requestAnimationFrame(() => requestAnimationFrame(ok))))
async function until(fn) {
  const start = performance.now()
  while (performance.now() - start < 8500) {
    if (await fn()) return
    await wait(20)
  }
  throw Error('Expected fixture boundary was not reached')
}
async function run(page, writes, activate) {
  const selections = [],
    frames = []
  let sockets = 0
  page.on('websocket', (socket) => {
    sockets++
    socket.on('framesent', ({ payload }) => {
      const f = JSON.parse(payload)
      if (f.type === 'transcript.subscribe') selections.push(f)
    })
    socket.on('framereceived', ({ payload }) => {
      const f = JSON.parse(payload)
      if (f.type === 'transcript.live') frames.push(f)
    })
  })
  const targets = page.waitForResponse(api + 'targets')
  await page.goto(origin)
  const { deviceId } = await login(page, 'admin', password, activate)
  const target = (await (await targets).json()).items[0]
  const base = api + 'targets/' + encodeURIComponent(target.id)
  const row = page.locator('.thread-entry').filter({ has: page.getByText('alpha current', { exact: true }) })
  await row.waitFor()
  const id = await row.getAttribute('data-thread-id')
  const path = select(base, id)
  const url = path + '/transcript?',
    activity = (t) => path + '/turns/' + t + '/activity?'
  const validActivity = (r, key) => {
    const q = new URL(r.url()).searchParams,
      req = r.request()
    return (
      req.method() === 'GET' &&
      req.headers()['x-rc-device'] === deviceId &&
      r.url().startsWith(activity(key)) &&
      q.get('limit') === '30' &&
      q.get('archived') === 'false' &&
      !q.has('cursor')
    )
  }
  const requests = []
  page.on('request', (req) => {
    if (req.url().startsWith(path)) requests.push(req)
  })
  const count = (prefix) => requests.filter((q) => q.url().startsWith(prefix)).length
  const pause = Promise.withResolvers(),
    release = Promise.withResolvers()
  let held = false
  await page.route('**/api/v2/targets/**', async (route) => {
    const req = route.request()
    if (held || !req.url().startsWith(url) || req.method() !== 'GET') return route.fallback()
    held = true
    const response = await route.fetch({ maxRedirects: 0 })
    pause.resolve(response)
    await release.promise
    await route.fulfill({ response })
  })
  let step = 0
  const advance = () => appendFileSync(process.env.FE5_READER_STAGE, Buffer.of(++step))
  const chat = page.locator('.chat .transcript')
  const marker = (name) => chat.getByText('Additional ' + name, { exact: true })
  const prior = chat.getByText('Previous independent message', { exact: true })
  const reply = chat.locator('.message.agent').filter({ hasText: 'Reading start' })
  const earlier = button(chat, '加载更早消息')
  const matches = (frame, key) =>
    frame.turns.some((t) => t.id === turn && t.items.some((i) => i.id === 'answer' && key(i)))
  const delta = (part) =>
    frames.find((f) => !f.reset && matches(f, (i) => i.delta === '\n\nAdditional ' + part))
  await activate(row.locator('.thread-row'))
  const first = await pause.promise
  const data = await first.json()
  const scoped = (f) => f.targetId === target.id && f.threadId === id && f.epoch === data.epoch
  const original = data.turns[0].items.find((i) => i.id === 'answer')
  await until(() => frames.some((f) => f.reset && matches(f, (i) => i.text === original.text)))
  const early = frames.find((f) => f.reset && matches(f, (i) => i.text === original.text))
  check(
    'FE5.live.first',
    first.ok() &&
      scoped(data) &&
      scoped(early) &&
      selections[0]?.subscription === early.subscription &&
      sockets === 1,
    '延迟首张历史页，先收到同一连接和范围的真实快照',
  )
  advance()
  await until(() => delta('part'))
  const pending = page.waitForResponse((r) => r.url().startsWith(url))
  release.resolve()
  const stale = await pending
  await marker('part').waitFor()
  if (rust) await activate(earlier)
  await prior.waitFor()
  await ready(page)
  check(
    'W12-085',
    stale.ok() &&
      !(await stale.json()).turns[0].items.find((i) => i.id === 'answer').text.includes('Additional part') &&
      scoped(delta('part')) &&
      (await marker('part').count()) === 1 &&
      (await reply.count()) === 1,
    '已收到正文增量后释放先前 H108 较短响应，原回复保留增量且未重复显示',
  )
  const follow = async () =>
    page.waitForFunction(() => {
      const el = document.querySelector('.chat .transcript.follow-latest')
      return el && Math.abs(el.scrollHeight - el.scrollTop - el.clientHeight) <= 3
    })
  await chat.evaluate((el) => {
    el.dispatchEvent(new WheelEvent('wheel', { deltaY: 900 }))
    el.scrollTop = el.scrollHeight
    el.dispatchEvent(new Event('scroll'))
  })
  await follow()
  advance()
  await marker('tail').waitFor()
  await follow()
  check(
    'W12-084.tail',
    scoped(delta('tail')) && (await marker('tail').count()) === 1 && (await prior.count()) === 1,
    '跟随状态下收到同一回复的新段，历史保留，滚动位置保持在末尾三像素以内',
  )
  await chat.evaluate((el, touch) => {
    el.dispatchEvent(touch ? new TouchEvent('touchmove') : new WheelEvent('wheel', { deltaY: -500 }))
    el.scrollTop = 155
    el.dispatchEvent(new Event('scroll'))
  }, narrow)
  await ready(page)
  const anchor = chat.getByText('Section 4', { exact: true })
  const top = () =>
    anchor.evaluate(
      (e) => e.getBoundingClientRect().top - e.closest('.transcript').getBoundingClientRect().top,
    )
  const before = await top()
  advance()
  await marker('anchor').waitFor()
  await ready(page)
  check(
    'W12-084.read',
    scoped(delta('anchor')) &&
      Math.abs((await top()) - before) <= 3 &&
      (await chat.evaluate((el) => !el.classList.contains('follow-latest') && el.scrollTop > 0)),
    '人工向前滚动后同一条回复继续增长，已有段落纵坐标不移动，未被强制带回末尾',
  )
  check(
    'W12-083',
    (await prior.count()) === 1 &&
      (await reply.count()) === 1 &&
      ['part', 'tail', 'anchor'].every((k) => delta(k)?.subscription === early.subscription) &&
      (await reply.locator('p').count()) === 42,
    '同一确认快照及三个真实增量合入同一条回复，更早历史仍在，没有多出相应行',
  )
  const toggle = chat.getByRole('switch', { name: '实时执行记录' })
  const live = chat.locator('.turn-activity.activity-body-inline')
  const result = page.waitForResponse((r) => r.url().startsWith(activity(turn)))
  await activate(toggle)
  const response = await result
  const sub = selections.at(-1).subscription
  await until(() => frames.some((f) => f.subscription === sub && f.reset))
  const events = () => frames.filter((f) => f.subscription === sub && f.activity?.turnId === turn)
  if (rust) await live.getByRole('alert').waitFor()
  else await live.getByText('本轮暂无可用执行记录。', { exact: true }).waitFor()
  const historyCalls = count(url)
  const itemCalls = () => count(path + '/items/')
  const initial = await response.json()
  const selected = selections.at(-1)
  check(
    'W14-014',
    selections.length === 2 &&
      sockets === 1 &&
      !Object.hasOwn(selections[0], 'activity') &&
      selected.activity === true &&
      sub > selections[0].subscription &&
      selected.scope.target === target.id &&
      selected.scope.threadId === id &&
      selected.scope.epoch === data.epoch &&
      (await toggle.getAttribute('aria-checked')) === 'true',
    '从未选执行到已选时，同一会话和代次更新订阅序号，按需附加执行标志',
  )
  check(
    rust ? 'FE5.live.activity.blocked' : 'FE5.live.activity.empty',
    rust
      ? validActivity(response, turn) &&
          response.status() === 422 &&
          initial.code === 'NOT_IMPLEMENTED' &&
          events().length === 0 &&
          (await button(live, '重试').isEnabled())
      : response.ok() &&
          validActivity(response, turn) &&
          initial.items.length === 0 &&
          events().some((f) => f.reset && scoped(f) && f.activity.items.length === 0),
    rust
      ? 'Rust H109 明确拒绝且未提供实时活动快照，仅保留重试'
      : 'H109 与当前订阅的执行快照均为空，面板无虚构记录',
  )
  const initialCalls = count(activity(turn))
  advance()
  const record = live.locator('.tool-item').filter({ hasText: 'Stored observation' })
  const dialog = page.getByRole('dialog', { name: '输出详情', exact: true })
  const output = dialog.locator('pre')
  if (!rust) {
    await record.getByText('Partial record', { exact: true }).waitFor()
    await activate(button(record, '查看输出详情'))
    await output.filter({ hasText: 'Partial record' }).waitFor()
  }
  advance()
  if (!rust) {
    await output.filter({ hasText: 'Complete record' }).waitFor()
    const updates = events().filter(
      (f) => !f.reset && scoped(f) && f.activity.items.some((i) => i.id === 'sample'),
    )
    const observed = (f, expected) => f.activity.items.find((i) => i.id === 'sample')?.output === expected
    const full = record.locator('.tool-content > pre').filter({ hasText: 'Complete record' })
    await full.waitFor({ state: 'attached' })
    check(
      'W14-015',
      updates.some((f) => observed(f, 'Partial record')) &&
        updates.some((f) => !f.turns.length && observed(f, 'Complete record')) &&
        count(url) === historyCalls &&
        count(activity(turn)) === 1 &&
        initialCalls === 1 &&
        (await record.count()) === 1,
      '同轮执行项更新时收到正文为空的执行帧，无历史或执行页重读，行内仅有一条',
    )
    check(
      'W14-167',
      (await dialog.isVisible()) &&
        (await output.textContent()) === 'Complete record' &&
        (await full.count()) === 1 &&
        !(await record.getByText('Partial record', { exact: true }).count()) &&
        itemCalls() === 0 &&
        (await dialog.evaluate((el) => el.contains(document.activeElement))),
      '已打开详情与同一行共同刷新到完整值，焦点保留在对话框内且没有 H094',
    )
    await activate(button(dialog, '关闭详情'))
    await dialog.waitFor({ state: 'hidden' })
  }
  for (let i = 0; i < 5; i++) {
    advance()
    if (!rust) await live.getByText('Observation ' + (i * 6 + 5), { exact: true }).waitFor()
  }
  advance()
  await marker('seen').waitFor()
  const rows = live.locator('.tool-item')
  const labels = await rows.locator('.tool-content > pre').allTextContents()
  if (rust) {
    check(
      'W14-055.blocked',
      events().length === 0 &&
        frames.every((f) => !f.activity) &&
        (await live.getByRole('alert').isVisible()) &&
        !(await rows.count()) &&
        !itemCalls() &&
        delta('seen')?.subscription === sub,
      'Rust 后续正文增量已抵达，无活动帧，无伪造执行记录或输出请求',
    )
  } else {
    const received = events()
      .filter((f) => !f.reset && scoped(f))
      .flatMap((f) => f.activity.items.map((i) => i.id))
    check(
      'W14-055',
      events().every((f) => f.activity.items.length <= 8) &&
        received.includes('sample') &&
        new Set(received).size === 31 &&
        !(await record.count()) &&
        labels.length === 30 &&
        labels.every((v, i) => v === 'Observation ' + i) &&
        (await rows.count()) === 30 &&
        count(activity(turn)) === 1 &&
        !itemCalls(),
      '重叠活动快照共 31 个键，同 ID 覆盖后保留最后 30 条且顺序正确，未再次补读',
    )
  }
  const previous = button(chat, '执行记录')
  const oldCount = await previous.count()
  const next = page.waitForResponse((r) => r.url().startsWith(activity(latest)))
  next.catch(() => undefined)
  advance()
  await chat.getByText('Another turn', { exact: true }).waitFor()
  const current = await next
  const fresh = await current.json()
  if (rust) await live.getByRole('alert').waitFor()
  else await live.getByText('本轮暂无可用执行记录。', { exact: true }).waitFor()
  await ready(page)
  check(
    rust ? 'W14-018.blocked' : 'W14-018',
    (rust
      ? validActivity(current, latest) && current.status() === 422 && fresh.code === 'NOT_IMPLEMENTED'
      : current.ok() && validActivity(current, latest) && !fresh.items.length) &&
      selections.length === 2 &&
      sockets === 1 &&
      count(activity(latest)) === 1 &&
      count(activity(turn)) === 1 &&
      (await previous.count()) === oldCount + 1 &&
      (await previous.last().getAttribute('aria-expanded')) === 'false' &&
      (await toggle.getAttribute('aria-checked')) === 'true' &&
      (await live.count()) === 1 &&
      !(await rows.count()),
    '新一轮自动加载自己的执行页，上一轮改为按需展开，开关和订阅不重建' + (rust ? '，执行读取仍被拒绝' : ''),
  )
  if (!rust) {
    check(
      'W14-016.turn',
      events().length > 0 &&
        frames.some(
          (f) =>
            scoped(f) && f.subscription === sub && f.activity?.turnId === latest && !f.activity.items.length,
        ) &&
        !(await live.getByText('Observation 29', { exact: true }).count()) &&
        !(await live.locator('pre').count()),
      '保留订阅跨轮切换后，前一轮 30 项不串入新轮的空执行快照',
    )
  }
}
await pair(() => fixture(narrow, run, permit))
