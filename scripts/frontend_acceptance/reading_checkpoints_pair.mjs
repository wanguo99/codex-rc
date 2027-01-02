// Real H108 pages plus real H102/H103 reads and writes. Only the gestures
// and lifecycle events are synthetic. The observer forwards fetch untouched.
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
const activeAccess = readerAccess()
const rust = mode === 'rust'
const params = (r) => new URL(r.url()).searchParams
const ready = (page) =>
  page.evaluate(() => new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(done))))
async function run(page, writes, activate) {
  const initial = page.waitForResponse(api + 'targets')
  await page.goto(origin)
  const { deviceId } = await login(page, 'admin', password, activate)
  const target = (await (await initial).json()).items[0]
  const base = api + 'targets/' + encodeURIComponent(target.id)
  const row = page.locator('.thread-entry').filter({ has: page.getByText('alpha history', { exact: true }) })
  await row.waitFor()
  const id = await row.getAttribute('data-thread-id')
  const path = select(base, id)
  const history = path + '/transcript?',
    reading = path + '/reading?'
  const chat = page.locator('.chat .transcript')
  const earlier = button(chat, '加载更早消息')
  const latest = button(page, '跳到最新消息')
  const rows = chat.locator('[data-message-key]')
  const pages = [],
    requests = []
  page.on('request', (r) => {
    if (r.url().startsWith(reading)) requests.push(r)
  })
  page.on('response', (r) => {
    if (r.url().startsWith(history)) pages.push(r)
  })
  await page.evaluate((prefix) => {
    const original = window.fetch
    window.readingEvents = []
    window.fetch = function (input, init) {
      if (
        new URL(input instanceof Request ? input.url : input, location.href).href.startsWith(prefix) &&
        init?.method === 'PATCH'
      ) {
        window.readingEvents.push({ keepalive: init.keepalive, elapsed: performance.now() - window.movedAt })
      }
      return original.apply(this, arguments)
    }
  }, reading)
  const read = page.waitForResponse((r) => r.url().startsWith(reading))
  read.catch(() => undefined)
  const first = page.waitForResponse((r) => r.url().startsWith(history))
  await activate(row.locator('.thread-row'))
  const head = await first
  const data = await head.json(),
    state = await read
  const position = await state.json()
  const scope = params(state).get('scope')
  const timing = chat.locator('.turn-completion')
  await timing.waitFor()
  check(
    'FE5.split.open',
    head.ok() &&
      data.threadId === id &&
      data.targetId === target.id &&
      data.turns.length === 1 &&
      data.turns[0].id === 'split-turn' &&
      data.turns[0].status === 'completed' &&
      data.turns[0].durationMs === 7000 &&
      data.nextCursor &&
      !params(head).has('cursor') &&
      state.ok() &&
      !position.mark &&
      scope &&
      params(state).get('epoch') === data.epoch,
    '真实单轮首屏带续页游标和原生成时，阅读位置最初为空',
  )
  let cursor = data.nextCursor
  const loaded = data.turns[0].items.map((i) => i.id)
  while (cursor) {
    const result = page.waitForResponse(
      (r) => r.url().startsWith(history) && params(r).get('cursor') === cursor,
    )
    result.catch(() => undefined)
    await activate(earlier)
    const response = await result
    const body = await response.json()
    const record = body.turns[0]
    loaded.unshift(...record.items.map((i) => i.id))
    await rows.nth(loaded.length - 1).waitFor()
    const actual = await rows.evaluateAll((nodes) => nodes.map((e) => JSON.parse(e.dataset.messageKey)))
    check(
      'W12-081.' + loaded.length,
      response.ok() &&
        body.epoch === data.epoch &&
        body.threadId === id &&
        body.targetId === target.id &&
        record.id === 'split-turn' &&
        cursor !== body.nextCursor &&
        actual.length === loaded.length &&
        actual.every(
          ([turn, item], i) =>
            turn === record.id && item === loaded[i] && item === 'line-' + (36 - loaded.length + i),
        ) &&
        !(await chat.getByRole('button', { name: /继续加载中间记录/ }).count()),
      '按前页游标补齐同一轮，逐一核对原生顺序和消息锚点，共 ' + loaded.length + ' 条',
    )
    check(
      'W12-087.' + loaded.length,
      record.status === 'inProgress' &&
        record.durationMs == null &&
        (await timing.count()) === 1 &&
        (await timing.getByText('Worked for 7s', { exact: true }).count()) === 1 &&
        (await timing.locator('time').getAttribute('datetime')) === new Date(107000).toISOString(),
      '旧页显示进行中且无耗时，合并后仍只保留已完成标记、原生七秒耗时和时间',
    )
    cursor = body.nextCursor
  }
  await earlier.waitFor({ state: 'detached' })
  await ready(page)
  check(
    'FE5.split.end',
    pages.length === (rust ? 3 : 2) && loaded.length === 35 && new Set(loaded).size === 35,
    '35 项合并完毕，最后一页撤销继续入口',
  )
  const patched = () => requests.filter((r) => r.method() === 'PATCH')
  async function move(number, lifecycle) {
    await chat.evaluate(
      (el, { number, lifecycle, narrow }) => {
        const node = el.querySelectorAll('[data-message-key]')[number - 1]
        el.dispatchEvent(
          narrow ? new TouchEvent('touchmove') : new WheelEvent('wheel', { deltaY: number ? -500 : 500 }),
        )
        window.movedAt = performance.now()
        el.scrollTop = number
          ? el.scrollTop + node.getBoundingClientRect().top - el.getBoundingClientRect().top + 12
          : el.scrollHeight
        el.dispatchEvent(new Event('scroll'))
        if (lifecycle === 'pagehide') window.dispatchEvent(new Event('pagehide'))
        if (lifecycle === 'visibilitychange') document.dispatchEvent(new Event('visibilitychange'))
      },
      { number, lifecycle, narrow },
    )
  }
  let revision = position.revision
  async function checkpoint(number, action) {
    const before = patched().length
    const pending = page.waitForResponse(
      (r) => r.url().startsWith(reading) && r.request().method() === 'PATCH',
    )
    pending.catch(() => undefined)
    await action()
    const response = await pending
    const saved = await response.json()
    const req = response.request(),
      sent = req.postDataJSON()
    const observed = await page.evaluate(() => window.readingEvents.at(-1))
    const valid =
      response.ok() &&
      req.headers()['x-rc-device'] === deviceId &&
      params(req).get('scope') === scope &&
      params(req).get('epoch') === data.epoch &&
      params(req).get('archived') === 'false' &&
      patched().length === before + 1 &&
      sent.revision === revision &&
      saved.revision === revision + 1 &&
      observed.keepalive === true &&
      (number
        ? saved.mark?.turn === 'split-turn' &&
          saved.mark.item === 'line-' + number &&
          Math.abs(saved.mark.offset + 12) <= 3 &&
          sent.mark.item === saved.mark.item
        : sent.mark === null && saved.mark === null)
    revision = saved.revision
    return { valid, elapsed: observed.elapsed }
  }
  const deferred = await checkpoint(15, async () => {
    await move(19)
    await page.waitForTimeout(180)
    await move(15)
  })
  check(
    'W12-209',
    deferred.valid && deferred.elapsed >= 999 && patched().length === 1,
    '两次滚动相隔 180 毫秒，末次静止约一秒才提交一份最后位置',
  )
  const bottom = await checkpoint(0, () => move(0))
  check(
    'W12-210',
    bottom.valid &&
      bottom.elapsed < 1000 &&
      (await chat.evaluate((e) => e.classList.contains('follow-latest'))),
    '人工滚到底恢复跟随，立即按上一修订保存空锚点',
  )
  const away = await checkpoint(16, () => move(16, 'pagehide'))
  check(
    'W12-213',
    away.valid && away.elapsed < 1000,
    '模拟 pagehide，在静止计时到期之前发出带 keepalive 的最后定位',
  )
  const changed = await checkpoint(14, () => move(14, 'visibilitychange'))
  check(
    'W12-214',
    changed.valid && changed.elapsed < 1000,
    '模拟 visibilitychange，提前保存最后一次滚动位置并沿用正确修订',
  )
  const refresh = page.waitForResponse((r) => r.url().startsWith(history) && !params(r).has('cursor'))
  refresh.catch(() => undefined)
  const jumped = await checkpoint(0, async () => {
    await move(12)
    await activate(latest)
  })
  check(
    'W12-211',
    jumped.valid &&
      jumped.elapsed < 1000 &&
      (await refresh).ok() &&
      (await chat.evaluate((e) => e.classList.contains('follow-latest'))),
    '跳到最新消息时覆盖尚未提交的旧位置，立即保存空锚点并核对最新页',
  )
  await ready(page)
  if (narrow) {
    const returned = await checkpoint(11, async () => {
      await move(11)
      await activate(button(page, '返回会话列表'))
    })
    await row.waitFor()
    check(
      'W12-216',
      returned.valid && returned.elapsed < 1000 && (await chat.isHidden()),
      '手机返回列表前立即提交上一次定位，聊天区已退出',
    )
  } else {
    const active = page
      .locator('.thread-entry')
      .filter({ has: page.getByText('alpha current', { exact: true }) })
    const nextPath = activeAccess.select(base, await active.getAttribute('data-thread-id'))
    const reset = await checkpoint(10, async () => {
      await move(10)
      await activate(active.locator('.thread-row'))
    })
    await chat.getByText('alpha paired message', { exact: true }).waitFor()
    check(
      'W12-217',
      reset.valid &&
        reset.elapsed < 1000 &&
        !(await chat.getByText('Section 10', { exact: true }).count()) &&
        nextPath !== path,
      '桌面改选另一会话时重置阅读器，原定位仍按旧会话和代次立即落下，未写给新会话',
    )
  }
  check(
    'FE5.split.readonly',
    writes.filter((url) => url.startsWith(reading)).length === patched().length &&
      writes.every(
        (url) => url === api + 'auth/login' || url === base + '/preferences' || url.startsWith(reading),
      ),
    '除登录、阅读位置及已读偏好之外没有写操作',
  )
}
await pair(() => fixture(narrow, run, (req) => permit(req) || activeAccess.permit(req)))
