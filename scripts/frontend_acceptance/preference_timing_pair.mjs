// One browser sees two authorized synthetic targets with matching native IDs.
// Real responses are delayed in both orders to exercise the shared revision.
import { isDeepStrictEqual as same } from 'node:util'
import { setTimeout as wait } from 'node:timers/promises'
import {
  api,
  mode,
  narrow,
  origin,
  password,
  login,
  button,
  check,
  fixture,
  pair,
} from './registry_fixture.mjs'
import { sessionFilter } from '../../frontend/tests/session-filter.mjs'
const rust = mode === 'rust'
const orderUrl = api + 'session-order'
const prefs = (id) => api + 'targets/' + encodeURIComponent(id) + '/preferences'
const entries = (p) => p.locator('.thread-entry')
const sort = (p) => p.getByLabel('会话排序', { exact: true })
const names = (p) => entries(p).locator('.session-title-text').allTextContents()
const next = async (fn) => {
  const start = performance.now()
  while (performance.now() - start < 10000) {
    if (await fn()) return
    await wait(40)
  }
  throw Error('Expected scoped ordering update was not observed')
}
async function device(run) {
  let allow
  await fixture(
    narrow,
    async (page, writes, activate) => {
      const readings = [],
        pages = [],
        requests = []
      page.on('request', (r) => {
        if (r.url().endsWith('/preferences') || r.url() === orderUrl) requests.push(r)
      })
      page.on('response', (r) => {
        if (r.url().includes('/threads?') || r.url().endsWith('/active-threads')) pages.push(r)

        if (r.url().endsWith('/preferences') && r.request().method() === 'GET') readings.push(r)
      })
      const initial = page.waitForResponse(api + 'targets')
      await page.goto(origin)
      const { deviceId } = await login(page, 'admin', password, activate)
      const targets = (await (await initial).json()).items
      await entries(page).nth(3).waitFor()
      await next(() => targets.every((t) => readings.some((r) => r.url() === prefs(t.id))))
      const views = await Promise.all(
        targets.map((t) => readings.find((r) => r.url() === prefs(t.id)).json()),
      )
      const list = await entries(page).evaluateAll((els) =>
        els.map((e) => ({
          id: e.dataset.threadId,
          title: e.querySelector('.session-title-text').textContent,
        })),
      )
      const byName = (title) => targets.find((t) => title.startsWith(t.label + ' ')).id
      const rows = new Map(list.map((r) => [r.title, { id: r.id, target: byName(r.title) }]))
      const ref = (t) => views.find((v) => v.targetId === t)
      allow = (q) => {
        if (
          q.method() === 'PATCH' &&
          q.headers()['x-rc-device'] === deviceId &&
          q.url().includes('/reading?')
        ) {
          const u = new URL(q.url())
          return [...rows.values()].some(
            ({ target, id }) =>
              q
                .url()
                .startsWith(
                  api +
                    'targets/' +
                    encodeURIComponent(target) +
                    '/threads/' +
                    encodeURIComponent(id) +
                    '/reading?',
                ) &&
              u.searchParams.get('epoch') === ref(target).epoch &&
              u.searchParams.get('archived') === 'false' &&
              !!u.searchParams.get('scope'),
          )
        }
        if (q.method() !== 'PATCH' || q.headers()['x-rc-device'] !== deviceId) return false
        const body = q.postDataJSON()
        const valid = (t, id) => [...rows.values()].some((x) => x.id === id && x.target === t)
        const scoped = (x, t) =>
          ref(t)?.epoch === x.connectionEpoch && ref(t)?.scope === x.scope && Number.isSafeInteger(x.revision)
        if (q.url() === orderUrl)
          return (
            body.targets.length <= 2 &&
            body.targets.every(
              (x) => scoped(x, x.targetId) && Object.keys(x.positions).every((id) => valid(x.targetId, id)),
            )
          )
        const target = targets.find((t) => q.url() === prefs(t.id))
        return (
          !!target &&
          scoped(body, target.id) &&
          [...body.data.pins, ...body.data.manualOrder, ...Object.keys(body.data.seen)].every((id) =>
            valid(target.id, id),
          )
        )
      }
      check(
        'FE4.rank.open',
        targets.length === 2 &&
          rows.size === 4 &&
          new Set(list.map((x) => x.id)).size === 2 &&
          views.every((v) => v.writable && v.revision === 0 && v.scope && v.epoch) &&
          writes.length === 1,
        '两台授权目标各有两个会话，原始编号在两台设备中相同，使用各自可写偏好',
      )
      await run({ page, writes, activate, deviceId, targets, views, rows, readings, pages, requests, allow })
    },
    (q) => allow?.(q),
  )
}
async function run({ page, deviceId, rows, readings, pages, requests, allow, activate, views }) {
  const row = (name) => entries(page).filter({ has: page.getByText(name, { exact: true }) })
  const unread = (name) => row(name).locator('.unread-dot')
  const a = 'alpha current',
    b = 'beta current'
  const active = rows.get(a),
    other = rows.get(b)
  const observed = () => requests.filter((q) => q.method() === 'PATCH' && q.url() !== orderUrl)
  const orders = () => requests.filter((q) => q.url() === orderUrl)
  await sort(page).selectOption('title-asc')
  await next(async () => (await page.locator('.row-reorderable').count()) === 4)
  await wait(500)
  if (!rust) {
    await unread(a).waitFor()
    await unread(b).waitFor()
  }
  const catalogs = await Promise.all(pages.map((r) => r.json()))
  const version = (scope) =>
    catalogs
      .findLast(
        (c) => c.targetId === scope.target && c.threads.some((t) => t.id === scope.id && t.lastAgentVersion),
      )
      ?.threads.find((t) => t.id === scope.id)?.lastAgentVersion
  const gate = Promise.withResolvers(),
    release = Promise.withResolvers()
  await page.route(
    orderUrl,
    async (route) => {
      if (!allow(route.request())) return route.fallback()
      const r = await route.fetch({ maxRedirects: 0 })
      gate.resolve(r)
      await release.promise
      await route.fulfill({ response: r })
    },
    { times: 1 },
  )
  const initial = await names(page)
  const expected = initial.slice()
  ;[expected[1], expected[2]] = [expected[2], expected[1]]
  await entries(page).nth(1).locator('.thread-row').press('ArrowDown')
  const response = await Promise.race([
    gate.promise,
    wait(9000, undefined, { ref: false }).then(() => {
      throw Error('Missing order dispatch')
    }),
  ])
  const snapshots = await response.json().catch(() => null)
  const expectedView = (scope) => snapshots?.find((t) => t.targetId === scope.target)
  const before = observed().length
  async function read(name) {
    const selected = rows.get(name)
    const body = page.waitForResponse((r) =>
      r
        .url()
        .startsWith(
          api +
            'targets/' +
            encodeURIComponent(selected.target) +
            '/threads/' +
            encodeURIComponent(selected.id) +
            '/transcript?',
        ),
    )
    body.catch(() => undefined)
    await activate(row(name).locator('.thread-row'))
    const r = await body
    const data = await r.json()
    const message = page
      .locator('.chat .transcript')
      .getByText(name.split(' ')[0] + ' paired message', { exact: true })
    await message.waitFor()
    await wait(160)
    const tail = await page
      .locator('.chat .transcript')
      .evaluate(
        (el) =>
          document.visibilityState === 'visible' && el.scrollHeight - el.scrollTop - el.clientHeight <= 2,
      )
    if (
      !tail ||
      !r.ok() ||
      data.targetId !== selected.target ||
      data.threadId !== selected.id ||
      data.epoch !== views.find((t) => t.targetId === selected.target).epoch ||
      new URL(r.url()).searchParams.has('cursor') ||
      !data.turns.some((t) => t.items.some((i) => i.text === name.split(' ')[0] + ' paired message'))
    )
      throw Error()
  }
  async function leave() {
    if (narrow) await activate(button(page, '返回会话列表'))
    else {
      await activate(row('alpha history').locator('.thread-row'))
      await page.getByRole('heading', { name: 'alpha history', exact: true }).waitFor()
    }
  }
  await read(a)
  await leave()
  await read(a)
  await leave()
  const changed = await names(page)
  const repeated = orders().length === 1 && observed().length === before && same(changed, expected)
  const mark = readings.length
  const seen = page.waitForResponse(
    (r) => r.url() === prefs(active.target) && r.request().method() === 'PATCH',
    { timeout: 6000 },
  )
  seen.catch(() => undefined)
  release.resolve()
  if (rust) {
    await next(() => views.every((v) => readings.slice(mark).some((r) => r.url() === prefs(v.targetId))))
    const updated = await Promise.all(
      views.map((v) =>
        readings
          .slice(mark)
          .find((r) => r.url() === prefs(v.targetId))
          .json(),
      ),
    )
    check(
      'W09-221.blocked',
      response.status() === 405 &&
        repeated &&
        same(updated, views) &&
        !version(active) &&
        !version(other) &&
        !observed().length,
      'Rust H114 405，目录没有提供回复版本。两次阅读后回读原排序与原已读记录，未假写版本',
    )
    await read(b)
    await leave()
    check(
      'W09-105.blocked',
      !observed().length && !version(other) && !(await unread(b).count()),
      'Rust 可读对应的助手正文，H080 与 H052 未给出最后回复版本，不发送凭空生成的已读标记',
    )
  } else {
    const ack = await seen
    await unread(a).waitFor({ state: 'detached' })
    const result = await ack.json()
    const sent = ack.request().postDataJSON()
    const ranks = expectedView(active).manualRanks
    check(
      'W09-221',
      response.ok() &&
        repeated &&
        active.id === other.id &&
        !!version(active) &&
        sent.revision === expectedView(active).revision &&
        same(sent.data.seen, { [active.id]: version(active) }) &&
        ack.ok() &&
        result.revision === sent.revision + 1 &&
        same(result.data.seen, sent.data.seen) &&
        (await unread(b).count()) === 1 &&
        !(await unread(a).count()),
      '排序回执在途时打开未读会话并离开，排序确认后按新修订持久化当时可见的唯一回复版本，同号其他设备未读不变',
    )
    await wait(400)
    check(
      'W09-252',
      observed().length === before + 1 &&
        same(ranks, result.manualRanks) &&
        same(await names(page), expected) &&
        orders().length === 1,
      '排序确认前两次打开同条回复并到达最新，两个等待只生成一次已读保存，保留手动排名',
    )

    // Invert the race. Wait for the other account's new read version before
    // committing a second reorder, and leave the first account's seen set alone.
    const held = Promise.withResolvers(),
      resume = Promise.withResolvers()
    const target = prefs(other.target)
    let used = false
    const hold = async (route) => {
      if (used || !allow(route.request())) return route.fallback()
      used = true
      const r = await route.fetch({ maxRedirects: 0 })
      held.resolve({ r, q: route.request() })
      await resume.promise
      await route.fulfill({ response: r })
    }
    await page.route(target, hold)
    await read(b)
    const { r, q } = await Promise.race([
      held.promise,
      wait(8000, undefined, { ref: false }).then(() => {
        throw Error('Missing latest read marker')
      }),
    ])
    const updated = await r.json()
    const prior = expectedView(other)
    const sentRead = q.postDataJSON()
    check(
      'W09-105',
      r.ok() &&
        !!version(other) &&
        sentRead.connectionEpoch === prior.epoch &&
        sentRead.scope === prior.scope &&
        sentRead.revision === prior.revision &&
        updated.revision === prior.revision + 1 &&
        same(sentRead.data.seen, { [other.id]: version(other) }) &&
        same(updated.data.seen, sentRead.data.seen) &&
        observed().length === before + 2,
      '另一设备可见首屏没有锚点与游标，到达最新后只按此设备所见版本保存一次，作用域与修订匹配',
    )
    if (narrow) await leave()
    const moved = expected.slice()
    ;[moved[0], moved[1]] = [moved[1], moved[0]]
    const ordering = page.waitForResponse(orderUrl)
    ordering.catch(() => undefined)
    await row(expected[0]).locator('.thread-row').dragTo(row(expected[1]))
    await next(async () => !(await page.locator('.row-reorderable').count()))
    const waiting = orders().length === 1
    resume.resolve()
    const after = await ordering
    await page.unroute(target, hold)
    const sentOrder = after.request().postDataJSON()
    const second = await after.json()
    await next(async () => (await page.locator('.row-reorderable').count()) === 4)
    check(
      'W09-215',
      waiting &&
        after.ok() &&
        orders().length === 2 &&
        sentOrder.targets.length === 2 &&
        sentOrder.targets.find((t) => t.targetId === other.target).revision === updated.revision &&
        sentOrder.targets.find((t) => t.targetId === active.target).revision === result.revision &&
        [updated, result].every((v) =>
          same(second.find((t) => t.targetId === v.targetId).data.seen, v.data.seen),
        ) &&
        same(await names(page), moved) &&
        moved.every(
          (label, i) =>
            second.find((t) => t.targetId === rows.get(label).target).manualRanks[rows.get(label).id] === i,
        ),
      '浏览器指针拖动遇见在途已读写入，先不提交排序，收到回执后只用两目标新修订提交一次，保留各自所见版本和预期顺序',
    )
    if (!narrow) {
      const subset = moved.filter((name) => rows.get(name).target === other.target)
      const hidden = second.find((t) => t.targetId === active.target)
      const shown = second.find((t) => t.targetId === other.target)
      const ranks = shown.manualRanks
      const [x, y] = subset.map((name) => rows.get(name).id)
      const before = orders().length
      await sessionFilter(page, 'device').selectOption(other.target)
      await next(async () => same(await names(page), subset))
      const local = page.waitForResponse(orderUrl)
      local.catch(() => undefined)
      await row(subset[0]).locator('.thread-row').press('ArrowDown')
      const receipt = await local
      const visible = await receipt.json()
      const intent = receipt.request().postDataJSON()
      await next(async () => same(await names(page), [subset[1], subset[0]]))
      await sessionFilter(page, 'status').selectOption('all')
      const reordered = moved.map((title) =>
        title === subset[0] ? subset[1] : title === subset[1] ? subset[0] : title,
      )
      await next(async () => same(await names(page), reordered))
      const prior = await page.evaluate(
        async ({ url, id }) => {
          const res = await fetch(url, { headers: { 'x-rc-device': id } })
          if (!res.ok) throw Error()
          return res.json()
        },
        { url: prefs(active.target), id: deviceId },
      )
      check(
        'W09-208',
        receipt.ok() &&
          intent.targets.length === 1 &&
          intent.targets[0].targetId === other.target &&
          intent.targets[0].revision === shown.revision &&
          visible.length === 1 &&
          visible[0].targetId === other.target &&
          visible[0].revision === shown.revision + 1 &&
          visible[0].manualRanks[x] === ranks[y] &&
          visible[0].manualRanks[y] === ranks[x] &&
          same(prior, hidden) &&
          orders().length === before + 1 &&
          same(await names(page), reordered),
        '筛选 beta 后按 ArrowDown 仅交换其已占排名，隐藏 alpha 原排名、修订与已读记录未变，清除筛选后四行按跨目标名次展开',
      )
    }
  }
  const focus = row('alpha history')
  const pinId = rows.get('alpha history').id
  await activate(focus.locator('.row-more'))
  const total = observed().length
  const markLost = readings.length
  let saved, attempted
  const drop = async (route) => {
    const q = route.request()
    if (!allow(q)) return route.fallback()
    attempted = q.postDataJSON()
    const r = await route.fetch({ maxRedirects: 0 })
    if (r.ok()) saved = await r.json()
    await route.abort('failed')
  }
  await page.route(prefs(active.target), drop)
  await activate(button(focus, '置顶'))
  const warning = page.getByText(/alpha · .*网络连接异常/)
  await warning.waitFor()
  await focus.getByTitle('已置顶').waitFor()
  await page.unroute(prefs(active.target), drop)
  const exact = readings.slice(markLost).find((r) => r.url() === prefs(active.target))
  const restored = await exact.json()
  check(
    'W09-103',
    !!saved &&
      saved.revision === attempted.revision + 1 &&
      attempted.connectionEpoch === saved.epoch &&
      attempted.scope === saved.scope &&
      same(saved.data.pins, [pinId]) &&
      same(restored, saved) &&
      observed().length === total + 1 &&
      (await warning.count()) === 1 &&
      !(await page.getByText(/beta · .*网络连接异常/).count()) &&
      !(await row('beta history').getByTitle('已置顶').count()),
    '丢弃 alpha 首次置顶的真实成功回包，前端只提交一次，按原代次回读已持久偏好并仅对 alpha 提示网络失败，另一同号行未置顶',
  )
}
await pair(() => device(run))
