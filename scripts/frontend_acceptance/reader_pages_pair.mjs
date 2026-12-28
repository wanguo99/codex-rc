// Seven real history turns; each cursor must have been issued by the immediately preceding response.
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
import { isDeepStrictEqual as same } from 'node:util'

const rust = mode === 'rust'
const params = (r) => new URL(r.url()).searchParams
const ready = (page) =>
  page.evaluate(
    () => new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(() => resolve()))),
  )
const move = (chat, top) =>
  chat.evaluate(
    (el, { top, touch }) => {
      el.dispatchEvent(touch ? new TouchEvent('touchmove') : new WheelEvent('wheel', { deltaY: -500 }))
      el.scrollTop = top
      el.dispatchEvent(new Event('scroll'))
    },
    { top, touch: narrow },
  )
const pinned = (chat) =>
  chat.evaluate(
    (el) =>
      el.classList.contains('follow-latest') &&
      Math.abs(el.scrollHeight - el.scrollTop - el.clientHeight) <= 3,
  )
const offset = (el) =>
  el.evaluate((n) => n.getBoundingClientRect().top - n.closest('.transcript').getBoundingClientRect().top)
const anchors = (page) => page.locator('.transcript [data-message-key]')
const bubble = (page, n) => anchors(page).filter({ has: page.getByText('Chapter ' + n, { exact: true }) })

async function hold(page, match) {
  const paused = Promise.withResolvers()
  const release = Promise.withResolvers()
  const finished = Promise.withResolvers()
  let used = false
  await page.route('**/api/v2/targets/**', async (route) => {
    const req = route.request()
    if (used || req.method() !== 'GET' || !req.url().startsWith(api) || !match(req)) return route.fallback()
    used = true
    const response = await route.fetch({ maxRedirects: 0 })
    paused.resolve(response)
    await release.promise
    await route.fulfill({ response })
    finished.resolve()
  })
  return {
    waiting: paused.promise,
    send: async () => {
      release.resolve()
      await finished.promise
    },
  }
}
async function device(run) {
  const { select, permit } = readerAccess()
  await fixture(
    narrow,
    async (page, writes, activate) => {
      const init = page.waitForResponse(api + 'targets')
      await page.goto(origin)
      const { deviceId } = await login(page, 'admin', password, activate)
      const target = (await (await init).json()).items[0]
      const row = page
        .locator('.thread-entry')
        .filter({ has: page.getByText('alpha current', { exact: true }) })
      await row.waitFor()
      const id = await row.getAttribute('data-thread-id')
      const path = select(api + 'targets/' + encodeURIComponent(target.id), id)
      const url = path + '/transcript?',
        reading = path + '/reading?'
      const chat = page.locator('.chat .transcript')
      const older = button(chat, '加载更早消息')
      const requests = [],
        records = []
      page.on('request', (req) => {
        if (req.url().startsWith(url)) requests.push(req)
      })
      page.on('response', (res) => {
        if (res.url().startsWith(url)) records.push(res)
      })
      const next = (cursor) =>
        page.waitForResponse((r) => r.url().startsWith(url) && params(r).get('cursor') === cursor)
      const samePage = (data, epoch) =>
        data.targetId === target.id && data.threadId === id && data.epoch === epoch
      const follow = async () =>
        page.waitForFunction(() => {
          const el = document.querySelector('.chat .transcript.follow-latest')
          return el && Math.abs(el.scrollHeight - el.scrollTop - el.clientHeight) <= 3
        })
      const open = async () => {
        const first = next(null)
        const state = page.waitForResponse(
          (r) => r.url().startsWith(reading) && r.request().method() === 'GET',
        )
        // The controlled report handles the error if an earlier browser check fails.
        state.catch(() => undefined)
        await activate(row.locator('.thread-row'))
        const head = await first
        const data = await head.json()
        return { head, data, state }
      }
      await run({
        page,
        writes,
        activate,
        chat,
        older,
        url,
        reading,
        requests,
        records,
        next,
        samePage,
        deviceId,
        open,
        follow,
      })
      check(
        'FE5.read.scope',
        requests.every(
          (r) =>
            r.method() === 'GET' &&
            r.headers()['x-rc-device'] === deviceId &&
            params(r).get('archived') === 'false',
        ) &&
          writes.every(
            (r) => r === api + 'auth/login' || r.startsWith(reading) || r.endsWith('/preferences'),
          ),
        '所有消息页同设备、同目标和原始会话号，仅允许登录、阅读位置与已读标记写入',
      )
    },
    permit,
  )
}

let saved, scope, epoch, owner
async function browse({
  page,
  chat,
  older,
  url,
  reading,
  open,
  requests,
  records,
  next,
  activate,
  deviceId,
  samePage,
}) {
  owner = deviceId
  const first = rust
    ? null
    : await hold(page, (req) => req.url().startsWith(url) && params(req).has('cursor'))
  const { head, data, state } = await open()
  epoch = data.epoch
  await bubble(page, 0).waitFor()
  check(
    'W12-067',
    head.ok() &&
      samePage(data, epoch) &&
      !!epoch &&
      !params(head).has('cursor') &&
      data.turns.length === 1 &&
      data.turns[0].items[0].id === 'paragraph-0' &&
      !!data.nextCursor &&
      (await bubble(page, 0).count()) === 1,
    '普通首屏不传游标，目标、代次及原始编号一致，仅展示最新轮次一次',
  )
  if (!rust) {
    const paused = await first.waiting
    check(
      'W12-070',
      paused.ok() &&
        (await bubble(page, 0).isVisible()) &&
        (await bubble(page, 0).count()) === 1 &&
        !(await bubble(page, 2).count()) &&
        params(paused).get('cursor') === data.nextCursor,
      '预取补读响应尚未到达，先显示最新轮次一次，不把实时快照中已有的上一轮误算为预取结果',
    )
    await first.send()
  }
  const position = await state
  scope = params(position).get('scope')
  await older.waitFor()
  await page.locator('.transcript-content > button:enabled').first().waitFor()
  await ready(page)
  let cursor = data.nextCursor
  let earliest = 0
  if (!rust) {
    const tail = records.find((r) => params(r).has('cursor'))
    const previous = await tail.json()
    await bubble(page, 2).waitFor()
    check(
      'W12-071',
      data.prefetchOlder === true &&
        requests.length === 2 &&
        params(tail).get('cursor') === cursor &&
        samePage(previous, epoch) &&
        previous.turns.length === 2 &&
        !!previous.nextCursor &&
        (await bubble(page, 0).count()) === 1 &&
        (await older.isEnabled()),
      '首屏提示补读时仅预取一个历史页，合并两轮后仍有可用的手动入口',
    )
    earliest = 2
    cursor = previous.nextCursor
  } else
    check(
      'FE5.no-prefetch',
      data.prefetchOlder === false && requests.length === 1 && (await older.isEnabled()),
      'Rust 首屏明确不预取，仅有手动继续入口',
    )
  while (earliest < 3) {
    const pending = next(cursor)
    const count = requests.length
    await activate(older)
    const reply = await pending
    const body = await reply.json()
    const prior = earliest
    earliest += body.turns.length
    await bubble(page, earliest).waitFor()
    await ready(page)
    check(
      'W12-077.' + prior,
      reply.ok() &&
        samePage(body, epoch) &&
        params(reply).get('cursor') === cursor &&
        requests.length === count + 1 &&
        body.turns[0].items[0].id === 'paragraph-' + earliest &&
        !!body.nextCursor &&
        (await bubble(page, 0).count()) === 1 &&
        (await bubble(page, prior).count()) === 1,
      '点击一次加载更早消息，使用上一页返回的游标，新旧消息各保留一份',
    )
    cursor = body.nextCursor
  }
  while (cursor) {
    await ready(page)
    const last = earliest,
      count = requests.length
    const paused = await hold(page, (r) => r.url().startsWith(url) && params(r).get('cursor') === cursor)
    const reply = next(cursor)
    await move(chat, 20)
    const issued = await paused.waiting
    const visible = bubble(page, last)
    const before = await offset(visible)
    const scroll = await chat.evaluate((el) => ({ top: el.scrollTop, anchor: el.style.overflowAnchor }))
    check(
      'W12-078.' + last,
      issued.ok() &&
        params(issued).get('cursor') === cursor &&
        scroll.top < 40 &&
        requests.length === count + 1 &&
        (await older.isDisabled()) &&
        before >= -5 &&
        before < 100,
      '模拟向上滚动进入顶部四十像素，当前游标只请求一次，加载中禁用重复提交',
    )
    await move(chat, 75)
    await move(chat, 20)
    if (requests.length !== count + 1) throw Error()
    await paused.send()
    const answer = await reply
    const body = await answer.json()
    earliest += body.turns.length
    await bubble(page, earliest).waitFor()
    await ready(page)
    check(
      'W12-073.' + last,
      requests.length === count + 1 && params(answer).get('cursor') === cursor && body.nextCursor !== cursor,
      '翻页在途时再次上滚，未并发读取。结果推进游标后不再派发旧游标上的排队请求',
    )
    const anchored = await offset(visible)
    check(
      'W12-080.' + last,
      samePage(body, epoch) &&
        Math.abs(anchored - before) <= 3 &&
        (await chat.evaluate((el, anchor) => el.style.overflowAnchor === anchor, scroll.anchor)) &&
        (await visible.count()) === 1,
      '历史前插后可见原消息坐标偏差不超过三像素，滚动锚定样式复原',
    )
    cursor = body.nextCursor
  }
  await older.waitFor({ state: 'detached' })
  check(
    'W12-077.end',
    earliest === 6 &&
      (await anchors(page).count()) === 7 &&
      (await bubble(page, 6).count()) === 1 &&
      (await bubble(page, 0).count()) === 1,
    '末页无游标，七个轮次均已合并且不再显示续页按钮',
  )
  const response = page.waitForResponse(
    (r) =>
      r.url().startsWith(reading) &&
      r.request().method() === 'PATCH' &&
      r.request().postDataJSON().mark?.item === 'paragraph-6',
  )
  await move(chat, 340)
  const write = await response
  const payload = write.request().postDataJSON()
  const confirmed = await write.json()
  saved = confirmed.mark
  check(
    'FE5.read.mark',
    write.ok() &&
      !!scope &&
      saved.turn === 'earlier-6' &&
      saved.item === 'paragraph-6' &&
      saved.pages > 1 &&
      same(payload.mark, saved) &&
      !(await pinned(chat)),
    '向旧轮次滚动后保存该行的位置，记录跨页深度及位置',
  )
}
async function restore({ page, chat, requests, records, next, deviceId, samePage, activate, open, follow }) {
  const { state } = await open()
  const read = await state
  const location = await read.json()
  await bubble(page, 6).waitFor()
  await ready(page)
  const position = await offset(bubble(page, 6))
  let cursor = null
  for (const res of records) {
    const data = await res.json()
    if (!res.ok() || !samePage(data, epoch) || params(res).get('cursor') !== cursor) throw Error()
    cursor = data.nextCursor
  }
  check(
    'W12-219',
    owner !== deviceId &&
      params(read).get('scope') === scope &&
      same(location.mark, saved) &&
      records.length >= 3 &&
      records.length <= Math.min(saved.pages + 2, 32) &&
      !cursor &&
      position < 0 &&
      Math.abs(position - saved.offset) <= 3 &&
      !(await pinned(chat)),
    '另一独立设备仅沿本次首屏签发的游标逐页找回旧轮次和位置，未借用原设备游标',
  )
  const jump = button(page, '跳到最新消息')
  const before = requests.length
  const fresh = next(null)
  await activate(jump)
  const response = await fresh
  const refresh = await response.json()
  await follow()
  await ready(page)
  check(
    'W12-076.empty',
    response.ok() &&
      !refresh.turns.length &&
      !refresh.nextCursor &&
      (await anchors(page).count()) === 7 &&
      (await bubble(page, 6).count()) === 1 &&
      (await bubble(page, 0).count()) === 1,
    '重新核对最新页时服务返回空结果，保留七轮已确认历史，不清空当前会话',
  )
  check(
    narrow ? 'W12-148' : 'W12-147',
    response.ok() &&
      requests.length === before + 1 &&
      samePage(refresh, epoch) &&
      (await pinned(chat)) &&
      !(await jump.count()),
    '跳到最新消息时主动核对无游标最新页，恢复跟随并隐藏跳转入口',
  )
}

await pair(async () => {
  await device(browse)
  await device(restore)
})
