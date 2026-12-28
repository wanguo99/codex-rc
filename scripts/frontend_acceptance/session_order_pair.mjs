// Both temporary devices see exactly two authorized synthetic SSH targets.
// Raw thread IDs intentionally coincide across the targets.
import { isDeepStrictEqual as same } from 'node:util'
import { setTimeout as wait } from 'node:timers/promises'
import { api, mode, narrow, origin, password, login, check, fixture, pair } from './registry_fixture.mjs'
import { engine } from '../../frontend/tests/fixture-browser.mjs'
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
        events = [],
        requests = []
      page.on('websocket', (s) =>
        s.on('framereceived', ({ payload }) => {
          const f = JSON.parse(payload)
          if (f.type === 'targets.changed') events.push(f.targets)
        }),
      )
      page.on('request', (r) => {
        if (r.url().endsWith('/preferences') || r.url() === orderUrl) requests.push(r)
      })
      page.on('response', (r) => {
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
      await run({ page, writes, activate, deviceId, targets, views, rows, readings, events, requests, allow })
    },
    (q) => allow?.(q),
  )
}
async function gesture(page, index) {
  const rows = entries(page)
  if (!narrow) return rows.nth(index).locator('.thread-row').press('ArrowDown')
  const a = await rows.nth(index).locator('.thread-row').boundingBox()
  const b = await rows
    .nth(index + 1)
    .locator('.thread-row')
    .boundingBox()
  const x = a.x + Math.min(40, a.width / 3)
  // Chromium permits a genuine multi-step touch sequence. The other
  // engines use a browser pointer against the same narrow layout.
  if (engine === 'chromium') {
    const session = await page.context().newCDPSession(page)
    const touch = (type, y) =>
      session.send('Input.dispatchTouchEvent', { type, touchPoints: y ? [{ x, y, id: 1 }] : [] })
    try {
      await touch('touchStart', a.y + a.height * 0.5)
      await page.locator('.drag-preview').waitFor()
      await touch('touchMove', b.y + b.height * 0.75)
      await touch('touchEnd')
    } finally {
      await session.detach()
    }
    return
  }
  await page.mouse.move(x, a.y + a.height * 0.5)
  await page.mouse.down()
  await page.mouse.move(x, b.y + b.height * 0.75, { steps: 12 })
  await page.mouse.up()
}
async function interrupted(signal) {
  let timer
  try {
    return await Promise.race([
      signal,
      new Promise((_, reject) => {
        timer = setTimeout(() => reject(Error('Scoped write did not start')), 11000)
      }),
    ])
  } finally {
    clearTimeout(timer)
  }
}
async function run(primary, observer) {
  const { page, writes, rows, views, readings, targets } = primary
  const peer = observer.page
  await sort(peer).selectOption('manual')
  await sort(page).selectOption('title-asc')
  await next(async () => (await page.locator('.row-reorderable').count()) === 4)
  const initial = await names(page)
  const desired = initial.slice()
  const pos = initial.findIndex(
    (x, i) => i + 1 < initial.length && rows.get(x).target !== rows.get(initial[i + 1]).target,
  )
  ;[desired[pos], desired[pos + 1]] = [desired[pos + 1], desired[pos]]
  const count = readings.length
  const o = observer.readings.length
  const saving = page.waitForResponse(orderUrl)
  saving.catch(() => undefined)
  await gesture(page, pos)
  const response = await saving
  const sent = response.request().postDataJSON()
  const result = await response.json().catch(() => null)
  const byTarget = (set, key) => set.find((t) => t.targetId === key)
  const position = (set, name) => byTarget(set, rows.get(name).target)?.manualRanks[rows.get(name).id]
  const ordered = (value, expected) => expected.every((name, i) => position(value, name) === i)
  const valid =
    sent.targets.length === 2 &&
    !sent.pinned &&
    sent.targets.every((t) => {
      const snapshot = byTarget(views, t.targetId)
      return (
        same(Object.keys(t).sort(), ['connectionEpoch', 'positions', 'revision', 'scope', 'targetId']) &&
        t.connectionEpoch === snapshot.epoch &&
        t.scope === snapshot.scope &&
        t.revision === 0 &&
        Object.keys(t.positions).length === 2
      )
    }) &&
    desired.every(
      (title, i) => byTarget(sent.targets, rows.get(title).target)?.positions[rows.get(title).id] === i,
    )
  check(
    rust ? 'W09-243.blocked' : 'W09-243',
    valid &&
      writes.length === 2 &&
      response.request().headers()['x-rc-device'] === primary.deviceId &&
      (rust ? response.status() === 405 : response.ok() && ordered(result, desired)),
    '两个同号目标只提交各自账号、代次、修订和完整位置 0 至 3，不提交持久排名' +
      (rust ? '，Rust 拒绝 H114' : '，Python 保留全部位置'),
  )
  const pull = async (device, from) => {
    const slice = () => device.readings.slice(from)
    await next(() => targets.every((t) => slice().some((r) => r.url() === prefs(t.id))))
    const output = []
    for (const t of targets) {
      const r = slice().findLast((r) => r.url() === prefs(t.id))
      const v = await r.json()
      if (
        !r.ok() ||
        r.request().headers()['x-rc-device'] !== device.deviceId ||
        v.targetId !== t.id ||
        v.epoch !== byTarget(views, t.id).epoch
      )
        throw Error('Unexpected preference scope')
      output.push(v)
    }
    return output
  }
  const onPage = async (device, snapshots) =>
    Promise.all(
      snapshots.map((v) =>
        device.page.evaluate(
          async ({ url, id }) => {
            const response = await fetch(url, { headers: { 'x-rc-device': id } })
            if (!response.ok) throw Error('Preference readback failed')
            return response.json()
          },
          { url: prefs(v.targetId), id: device.deviceId },
        ),
      ),
    )
  if (rust) {
    const reread = await pull(primary, count)
    await next(async () => (await sort(page).inputValue()) === 'title-asc')
    check(
      'W09-127',
      response.status() === 405 &&
        same(reread, views) &&
        same(initial, await names(page)) &&
        observer.writes.length === 1 &&
        observer.readings.length === o &&
        (await sort(page).inputValue()) === 'title-asc',
      'Rust 拒绝 H114 后，自动重取两台参与设备偏好，修订和行序未改变，恢复此前的标题排序',
    )
  } else {
    const synced = await pull(observer, o)
    await next(async () => same(desired, await names(peer)))
    const notified = targets.every((t) =>
      observer.events.some(
        (f) => f[t.id]?.epoch === byTarget(views, t.id).epoch && f[t.id]?.preferencesRevision === 1,
      ),
    )
    const ack =
      result.length === 2 &&
      result.every(
        (v, i) =>
          v.targetId === sent.targets[i].targetId &&
          v.revision === 1 &&
          v.scope === sent.targets[i].scope &&
          same(v, byTarget(synced, v.targetId)),
      )
    check(
      'W09-242',
      ack && notified && ordered(synced, desired) && same(desired, await names(page)),
      '保存后每一目标修订各增一次，响应顺序与请求一致，第二台浏览器收到两端修订并按各自范围重取',
    )
    const auto =
      observer.writes.length === 1 &&
      (await sort(peer).inputValue()) === 'manual' &&
      same(desired, await names(peer))
    const reloading = observer.readings.length
    await peer.reload()
    const persisted = await pull(observer, reloading)
    await next(async () => same(desired, await names(peer)))
    check(
      narrow ? 'W09-254' : 'W09-255',
      auto &&
        same(synced, persisted) &&
        observer.writes.length === 1 &&
        ordered(persisted, desired) &&
        (await sort(peer).inputValue()) === 'manual' &&
        primary.deviceId !== observer.deviceId,
      (narrow ? '触摸布局用浏览器指针拖动' : '桌面使用 ArrowDown') +
        '，另一独立设备的手动排序页无操作自动同步，重载后仍保持，未写第二次排序',
    )
    // A second browser orders only one device, concurrently with an already
    // prepared two-device edit. No fields or revisions are fabricated.
    const label = rows.get(desired[0]).target
    const a = byTarget(synced, label)
    const b = synced.find((x) => x.targetId !== label)
    await sessionFilter(peer, 'device').selectOption(label)
    await next(
      async () =>
        (await entries(peer).count()) === 2 && (await peer.locator('.row-reorderable').count()) === 2,
    )
    await sort(page).selectOption('title-asc')
    const attempted = Promise.withResolvers(),
      release = Promise.withResolvers()
    await page.route(
      orderUrl,
      async (route) => {
        if (!primary.allow(route.request())) return route.fallback()
        attempted.resolve(route.request())
        await release.promise
        const response = await route.fetch({ maxRedirects: 0 })
        await route.fulfill({ response })
      },
      { times: 1 },
    )
    const conflict = page.waitForResponse(orderUrl)
    conflict.catch(() => undefined)
    await gesture(page, pos)
    const pending = await interrupted(attempted.promise)
    const change = peer.waitForResponse(orderUrl)
    change.catch(() => undefined)
    const previous = await names(peer)
    await gesture(peer, 0)
    const updated = await change
    const current = (await updated.json())[0]
    const touched = updated.request().postDataJSON()
    const known = await onPage(observer, [a, b])
    const left = (c) => c.manualRanks[rows.get(previous[0]).id]
    const right = (c) => c.manualRanks[rows.get(previous[1]).id]
    const kept =
      updated.ok() &&
      touched.targets.length === 1 &&
      touched.targets[0].targetId === label &&
      current.revision === 2 &&
      left(a) === right(current) &&
      right(a) === left(current) &&
      same(known, [current, b])
    check(
      'W09-248',
      kept && same(await names(peer), previous.slice().reverse()),
      '仅在某设备筛选范围交换已有槽位，另一设备的同号会话排名、手动顺序和修订均未变化',
    )
    check(
      'W09-245',
      kept &&
        touched.targets[0].revision === a.revision &&
        current.data.manualOrder.every((id) => a.data.manualOrder.includes(id)),
      '已排过序的两个原生编号再次提交前，SSH 对当前账号非归档目录按两条真实 ID 重新核验，没有恢复历史',
    )
    const from = readings.length
    release.resolve()
    const rejected = await conflict
    const refresh = await pull(primary, from)
    const message = page.getByText(/其他设备已更新偏好，已刷新，请重新应用本次修改/)
    await message.first().waitFor()
    const target = targets.find((t) => t.id === pending.postDataJSON().targets[0].targetId)
    await next(async () => (await sort(page).inputValue()) === 'title-asc')
    check(
      'W09-239',
      rejected.status() === 409 &&
        refresh.every((v) => same(v, byTarget(known, v.targetId))) &&
        primary.requests.filter((r) => r.url() === orderUrl).length === 2 &&
        (await message.first().innerText()).startsWith(target.label + ' · '),
      '同一时刻另一设备完成合法排序，旧双目标请求 409。原页只回读两台参与设备，首个目标提示重新应用，不重放旧写入',
    )
    check(
      'W09-127',
      same(await names(page), initial) &&
        (await sort(page).inputValue()) === 'title-asc' &&
        same(await onPage(primary, [a, b]), known),
      '双目标写冲突后当前页撤下乐观排序并恢复标题顺序，已保存的独立设备操作仍然有效',
    )
  }
  const held = Promise.withResolvers(),
    release = Promise.withResolvers()
  await page.route(
    orderUrl,
    async (route) => {
      if (!primary.allow(route.request())) return route.fallback()
      const r = await route.fetch({ maxRedirects: 0 })
      held.resolve(r)
      await release.promise
      await route.abort('failed')
    },
    { times: 1 },
  )
  const before = readings.length,
    original = primary.requests.filter((q) => q.url() === orderUrl).length
  await gesture(page, pos)
  const real = await interrupted(held.promise)
  await sort(page).selectOption('title-desc')
  release.resolve()
  const refreshed = await pull(primary, before)
  await next(async () => (await page.locator('.row-reorderable').count()) === 4)
  const actual = await onPage(primary, refreshed)
  check(
    'W09-241',
    primary.requests.filter((q) => q.url() === orderUrl).length === original + 1 &&
      same(actual, refreshed) &&
      (await sort(page).inputValue()) === 'title-desc' &&
      same(await names(page), initial.slice().reverse()) &&
      (rust ? real.status() === 405 && same(actual, views) : real.ok() && ordered(actual, desired)),
    '用户在写入间改选标题降序，随后丢失真实回包。强制重读后保留后选顺序，未再次派发' +
      (rust ? '，原请求被 Rust 拒绝' : '，已确认的服务端新排名可回读'),
  )
}
await pair(() => device((primary) => device((observer) => run(primary, observer))))
