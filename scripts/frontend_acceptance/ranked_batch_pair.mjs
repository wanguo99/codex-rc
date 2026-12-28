// Reorder a synthetic cohort first, then check exactly which ranks survive
// pin, unpin and mark-seen writes. No operation affects a native thread.
import { isDeepStrictEqual as same } from 'node:util'
import {
  api,
  mode,
  narrow,
  password,
  origin,
  button,
  login,
  check,
  fixture,
  pair,
} from './registry_fixture.mjs'
const rust = mode === 'rust',
  order = api + 'session-order'
const query = (r) => new URL(r.url()).searchParams
let pref, target, epoch, scope, device
const ids = new Set()
function permit(q) {
  if (q.method() !== 'PATCH' || q.headers()['x-rc-device'] !== device) return false
  const body = q.postDataJSON()
  const valid = (v) => v.connectionEpoch === epoch && v.scope === scope && Number.isSafeInteger(v.revision)
  if (q.url() === order) {
    const [t] = body.targets
    return (
      body.targets.length === 1 &&
      t.targetId === target &&
      valid(t) &&
      Object.keys(t.positions).every((id) => ids.has(id))
    )
  }
  return (
    q.url() === pref &&
    valid(body) &&
    [...body.data.pins, ...body.data.manualOrder, ...Object.keys(body.data.seen)].every((id) => ids.has(id))
  )
}
async function run(page, writes, activate) {
  const targets = page.waitForResponse(api + 'targets')
  const listed = (r) =>
    r.url().includes('/threads?') && query(r).get('archived') === 'false' && !query(r).has('cursor')
  const issued = page.waitForResponse(listed)
  const preferences = page.waitForResponse((r) => r.url().endsWith('/preferences'))
  await page.goto(origin)
  device = (await login(page, 'admin', password, activate)).deviceId
  target = (await (await targets).json()).items[0].id
  pref = api + 'targets/' + encodeURIComponent(target) + '/preferences'
  const initial = await (await issued).json()
  let value = await (await preferences).json()
  epoch = value.epoch
  scope = value.scope
  const row = (label) =>
    page.locator('.thread-entry').filter({ has: page.getByText('alpha ' + label, { exact: true }) })
  const live = row('current'),
    old = row('history'),
    cold = row('second')
  const more = page.getByRole('button', { name: /加载更多会话.*alpha/ })
  const continuation = page.waitForResponse(
    (r) => r.url().includes('/threads?') && query(r).get('cursor') === initial.nextCursor,
  )
  continuation.catch(() => undefined)
  await activate(more)
  const last = await (await continuation).json()
  await cold.waitFor()
  const id = (row) => row.getAttribute('data-thread-id')
  const active = await id(live),
    saved = await id(old),
    extra = await id(cold)
  for (const item of [active, saved, extra]) ids.add(item)
  const list = () => page.locator('.thread-entry').evaluateAll((els) => els.map((e) => e.dataset.threadId))
  const lookup = (t) => page.locator('.thread-entry[data-thread-id="' + t + '"]')
  const read = async () =>
    page.evaluate(
      async ({ pref, device }) => {
        const r = await fetch(pref, { headers: { 'x-rc-device': device } })
        if (!r.ok) throw Error('Scoped preference unavailable')
        return r.json()
      },
      { pref, device },
    )
  const send = async (url, act) => {
    const start = writes.length
    const reply = page.waitForResponse((r) => r.url() === url && r.request().method() === 'PATCH')
    reply.catch(() => undefined)
    await act()
    const r = await reply,
      body = r.request().postDataJSON(),
      data = await r.json().catch(() => null)
    if (writes.length !== start + 1) throw Error('Unexpected preference dispatch count')
    return { r, body, data }
  }
  const savedRanks = () => value.manualRanks ?? {}
  async function reorder(subset, pinned) {
    const old = value
    const previous = await list()
    const selected = previous.filter((x) => subset.includes(x))
    const source = lookup(selected[0]).locator('.row-reorderable')
    await source.waitFor()
    const { r, body, data } = await send(order, () => source.press('ArrowDown'))
    const expected = selected.slice()
    ;[expected[0], expected[1]] = [expected[1], expected[0]]
    if (rust) {
      check(
        'W09-244.blocked',
        r.status() === 405 &&
          (await read()).revision === 0 &&
          !(await live.locator('[title=已置顶]').count()),
        'Rust 不接受 H114，未提供持久排名或改变置顶，后续只验证未排名偏好',
      )
      return
    }
    value = data[0]
    const valid =
      r.ok() &&
      body.pinned === pinned &&
      body.targets[0].revision === old.revision &&
      value.revision === old.revision + 1 &&
      same(await read(), value) &&
      expected.every((x, i) => body.targets[0].positions[x] === i)
    if (pinned) {
      const prior = old.manualRanks[active]
      check(
        'W09-244',
        valid &&
          prior >= 0 &&
          Object.keys(old.manualRanks).length === 1 &&
          savedRanks()[active] === prior &&
          expected.every((x, i) => savedRanks()[x] === prior + i + 1) &&
          value.data.manualOrder.length === 3,
        '同一目标已有普通层排名，仅重排两个已置顶项目，保留原槽位，两个新增排名从全局最大值后依序分配',
      )
    } else {
      check(
        'FE4.rank.before',
        valid && expected.every((x, i) => savedRanks()[x] === i) && expected.length === 3,
        '当前页与刚取回的续页共三行，原始编号各有独立的手动排名',
      )
    }
  }
  async function batch(kind, items) {
    await activate(button(page, '批量管理'))
    const action = page.getByRole('combobox', { name: '批量操作', exact: true })
    await action.selectOption(kind)
    const ordered = [...new Set([...initial.threads, ...last.threads].map((t) => t.id))].filter((i) =>
      items.includes(i),
    )
    for (const t of [...ordered].reverse()) await activate(lookup(t).locator('.thread-row'))
    const submit = button(page, '确认（' + items.length + '）')
    const old = value
    const { r, body, data } = await send(pref, () => activate(submit))
    await button(page, '确认（0）').waitFor()
    const state = await read()
    const valid =
      r.ok() &&
      body.revision === old.revision &&
      data.revision === old.revision + 1 &&
      same(data, state) &&
      same(body.data, data.data) &&
      data.targetId === target &&
      data.scope === scope &&
      data.epoch === epoch &&
      !(await page.locator('.thread-entry input:checked').count()) &&
      same(data.data.manualOrder, old.data.manualOrder)
    value = data
    if (kind === 'pin') {
      const ranks = rust
        ? true
        : Object.keys(savedRanks()).length === 1 &&
          savedRanks()[active] === old.manualRanks[active] &&
          ordered.every((t) => t in old.manualRanks && !(t in savedRanks()))
      check(
        narrow ? 'W10-220.ranks' : 'W10-145.ranks',
        valid &&
          ranks &&
          same(data.data.pins, ordered) &&
          (await page.locator('.thread-entry.pinned').count()) === 2,
        '逆序选中两条历史行，按原列表顺序持久置顶，清空选择' +
          (rust ? '，Rust 没有手动排名前提' : '，仅跨层的两项失去原排名'),
      )
    } else if (kind === 'seen') {
      const expected = Object.fromEntries(
        [...initial.threads, ...last.threads]
          .filter((t) => ids.has(t.id))
          .map((t) => [t.id, t.lastAgentVersion ?? null]),
      )
      check(
        narrow ? 'W10-222.ranks' : 'W10-147.ranks',
        valid &&
          same(data.data.seen, expected) &&
          same(data.data.pins, old.data.pins) &&
          (rust || (Object.keys(savedRanks()).length === 3 && same(savedRanks(), old.manualRanks))),
        '批量已读按已确认的各条回复版本持久化，保留顺序与置顶' +
          (rust ? '，Rust 无排名' : '，普通和置顶三条已有排名均不变'),
      )
    } else {
      const ranks = rust
        ? true
        : Object.keys(savedRanks()).length === 2 &&
          !(saved in savedRanks()) &&
          savedRanks()[extra] === old.manualRanks[extra] &&
          savedRanks()[active] === old.manualRanks[active]
      check(
        narrow ? 'W10-221.ranks' : 'W10-146.ranks',
        valid &&
          ranks &&
          same(data.data.pins, [extra]) &&
          (await page.locator('.thread-entry.pinned').count()) === 1,
        '取消一项置顶，其他项目的置顶和顺序不变' + (rust ? '，Rust 无排名' : '，仅移除本次跨层行的持久排名'),
      )
    }
    await activate(button(page, '关闭批量管理'))
  }
  await reorder([...ids], false)
  await batch('pin', [saved, extra])
  if (!rust) await reorder([saved, extra], true)
  await batch('seen', [...ids])
  await batch('unpin', [saved])
  const head = page.waitForResponse(listed),
    prefetch = page.waitForResponse(pref)
  await page.reload()
  const issuedAgain = await head
  const received = await issuedAgain.json()
  const current = await (await prefetch).json()
  await more.waitFor()
  const restored = received.threads.some((x) => x.id === extra)
  const early = await cold.count()
  const newPage = page.waitForResponse(
    (r) => r.url().includes('/threads?') && query(r).get('cursor') === received.nextCursor,
  )
  newPage.catch(() => undefined)
  await activate(more)
  const next = await newPage
  const data = await next.json()
  await cold.waitFor()
  check(
    rust ? 'W09-253.different' : 'W09-253',
    same(current, value) &&
      same(current.data.pins, [extra]) &&
      received.targetId === target &&
      received.epoch === epoch &&
      !!received.nextCursor &&
      same(received.loadedIds, [active]) &&
      next.ok() &&
      data.threads.some((x) => x.id === extra) &&
      !data.nextCursor &&
      (await cold.count()) === 1 &&
      (await cold.locator('[title="已置顶"]').count()) === 1 &&
      (rust
        ? !restored && early === 0 && received.threads.length === 2
        : restored &&
          early === 1 &&
          received.threads.length === 3 &&
          received.nextCursor === initial.nextCursor),
    rust
      ? 'Rust H073 保留置顶，普通首页没有补入未加载的置顶行，手动续页才出现该行'
      : '普通首页追加账号已置顶的冷会话，不改变原游标或加载范围，手动续页后仍只有一行',
  )
}
await pair(() => fixture(narrow, run, permit))
