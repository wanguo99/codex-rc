// Desktop changes only the copy delivered to the browser after a successful
// H114. The saved preference and all subsequent H073 reads remain untouched.
// Narrow holds the real reply while one synthetic SSH target is revoked.
import { isDeepStrictEqual as same } from 'node:util'
import { sessionFilter } from '../../frontend/tests/session-filter.mjs'
import { api, check, fixture, login, mode, narrow, origin, pair, password } from './registry_fixture.mjs'
import { signal } from './plan_fixture.mjs'

const rust = mode === 'rust'
const order = api + 'session-order',
  prefs = (id) => api + 'targets/' + encodeURIComponent(id) + '/preferences'
const invalid = '会话排序结果不完整，请刷新。'
const changed = '偏好作用域已变化，请重新核对。'
function variations(id) {
  return [
    [
      'W09-226',
      invalid,
      ([, b]) => {
        b.manualRanks = {}
      },
    ],
    [
      'W09-227',
      invalid,
      ([, b]) => {
        b.manualRanks[id] = 0
      },
    ],
    [
      'W09-228',
      invalid,
      ([a]) => {
        a.manualRanks[id] = 2
      },
    ],
    [
      'W09-229',
      invalid,
      ([, b]) => {
        b.manualRanks[id] = 1.5
      },
    ],
    [
      'W09-230',
      invalid,
      ([, b]) => {
        b.manualRanks[id] = Number.MAX_SAFE_INTEGER + 1
      },
    ],
    [
      'W09-231',
      invalid,
      ([, b]) => {
        b.targetId = 'synthetic-other'
      },
    ],
    [
      'W09-232',
      invalid,
      ([, b]) => {
        b.epoch = 'synthetic-stale'
      },
    ],
    ['W09-233', changed, (data) => data.reverse()],
    ['W09-234', changed, (data) => data.push({ ...data[0], targetId: 'synthetic-extra' })],
    ['W09-235', invalid, (data) => data.pop()],
    [
      'W09-236',
      changed,
      ([, b]) => {
        b.scope = 'synthetic-other'
      },
    ],
    [
      'W09-237',
      changed,
      ([, b]) => {
        b.revision--
      },
    ],
    [
      'W09-238',
      changed,
      ([, b]) => {
        b.revision++
      },
    ],
  ]
}
const by = (list, t) => list.find((v) => v.targetId === t)
async function run(page, writes, activate) {
  const initial = page.waitForResponse(api + 'targets')
  const reads = [],
    transactions = [],
    requests = []
  page.on('request', (q) => {
    if (q.url() === order) transactions.push(q)
    if (q.method() === 'GET' && q.url().endsWith('/preferences')) requests.push(q)
  })
  page.on('response', (r) => {
    if (r.request().method() === 'GET' && r.url().endsWith('/preferences')) reads.push(r)
  })
  await page.goto(origin)
  const device = (await login(page, 'admin', password, activate)).deviceId
  const targets = (await (await initial).json()).items
  const id = (label) => targets.find((t) => t.label === label).id
  const alpha = id('alpha'),
    beta = id('beta')
  const rows = page.locator('.thread-entry')
  const title = rows.locator('.session-title-text')
  const raw = async (index) => rows.nth(index).getAttribute('data-thread-id')
  const view = async (offset, t) => {
    const url = prefs(t)
    const r = reads.slice(offset).find((r) => r.url() === url) ?? (await page.waitForResponse(url))
    if (!r.ok() || r.request().headers()['x-rc-device'] !== device) throw Error()
    return r.json()
  }
  const latest = (offset) => Promise.all([view(offset, beta), view(offset, alpha)])
  let views = await latest(0)
  await page.getByLabel('会话排序', { exact: true }).selectOption('title-asc')
  const stable = async () => {
    await page.waitForFunction(
      () => document.querySelector('select[aria-label="会话排序"]')?.value === 'title-asc',
    )
    await rows.nth(0).getByText('alpha current', { exact: true }).waitFor()
    await rows.nth(1).getByText('beta current', { exact: true }).waitFor()
    await page.locator('.row-reorderable').nth(3).waitFor()
  }
  await stable()
  const key = await raw(0)
  check(
    'FE4.receipt.start',
    key &&
      (await raw(1)) === key &&
      views.every((v) => v.writable && v.epoch && v.scope && v.revision === 1 && same(v.data.pins, [key])) &&
      writes.length === 1,
    '两台授权目标分别预置一个同原始号的置顶项，按标题升序，两条均能调整',
  )
  const valid = (q) => {
    if (q.url() !== order || q.method() !== 'PATCH' || q.headers()['x-rc-device'] !== device) return false
    const { pinned, targets } = q.postDataJSON()
    return (
      pinned &&
      targets.length === 2 &&
      targets.every(
        (t, i) =>
          t.targetId === views[i].targetId &&
          t.connectionEpoch === views[i].epoch &&
          t.scope === views[i].scope &&
          t.revision === views[i].revision &&
          same(t.positions, { [key]: i }),
      )
    )
  }
  const stored = (data) =>
    data.length === 2 &&
    data.every(
      (v, i) =>
        v.targetId === views[i].targetId &&
        v.epoch === views[i].epoch &&
        v.scope === views[i].scope &&
        v.revision === views[i].revision + 1 &&
        same(v.manualRanks, { [key]: i }) &&
        same(v.data.pins, [key]),
    )
  if (narrow) {
    const held = Promise.withResolvers(),
      release = Promise.withResolvers()
    const response = page.waitForResponse(order)
    response.catch(() => {})
    await page.route(
      order,
      async (route) => {
        if (!valid(route.request())) return route.fallback()
        const r = await route.fetch({ maxRedirects: 0 })
        held.resolve(r)
        await release.promise
        await route.fulfill({ response: r })
      },
      { times: 1 },
    )
    const src = await rows.first().locator('.thread-text').boundingBox()
    const dest = await rows.nth(1).locator('.thread-row').boundingBox()
    await page.mouse.move(src.x + 12, src.y + 10)
    await page.mouse.down()
    await page.mouse.move(src.x + 12, dest.y + dest.height - 10, { steps: 12 })
    await page.mouse.up()
    const result = await Promise.race([held.promise, response])
    const saved = rust ? views : await result.json()
    check(
      'FE4.receipt.held',
      transactions.length === 1 &&
        valid(transactions[0]) &&
        (rust ? result.status() === 405 : result.ok() && stored(saved)),
      '窄屏实际指针重排后暂扣真实结果，尚未交付页面',
    )
    const target = sessionFilter(page, 'device')
    await target.selectOption(alpha)
    await rows.nth(2).waitFor({ state: 'detached' })
    const selected = await target.inputValue()
    const list = page.waitForResponse(api + 'targets')
    await signal('revoke')
    const refreshed = await (await list).json()
    await rows.first().getByText('beta current', { exact: true }).waitFor()
    check(
      'W09-014',
      selected === alpha &&
        refreshed.items.length === 1 &&
        refreshed.items[0].id === beta &&
        (await target.inputValue()) === '' &&
        (await rows.count()) === 2 &&
        !(await title.allTextContents()).some((t) => t.startsWith('alpha')),
      '已选临时目标撤权，H045 只返回另一目标后筛选回全部，不再显示已撤目标',
    )
    const offset = reads.length,
      from = requests.length
    release.resolve()
    const reply = await response
    const survivor = await view(offset, beta)
    // Only one pinned item remains. Its pin control must be usable again.
    await activate(rows.first().locator('.row-more'))
    await rows.first().locator('.quick-pin:enabled').waitFor()
    check(
      rust ? 'W09-240.blocked' : 'W09-240',
      reply.status() === result.status() &&
        same(survivor, by(saved, beta)) &&
        requests.slice(from).every((q) => q.url() === prefs(beta)) &&
        (await rows.count()) === 2 &&
        !(await title.allTextContents()).some((t) => t.startsWith('alpha')) &&
        !(await page.locator('.drag-preview').count()) &&
        transactions.length === 1 &&
        writes.length === 1,
      rust
        ? 'Rust H114 的真实 405 迟到，仅重新读取仍在授权内的目标，未恢复失权设备'
        : '成功 H114 暂扣期间一端撤权，交付原回执后只回读存续目标的真实修订，未恢复失权设备或重发',
    )
    return
  }
  if (rust) {
    // No invented Rust success. A refusal cannot exercise the copy mutations.
    await page.route(order, (route) => (valid(route.request()) ? route.continue() : route.fallback()), {
      times: 1,
    })
    const offset = reads.length
    const [denied] = await Promise.all([
      page.waitForResponse(order),
      rows.first().locator('.thread-row').press('ArrowDown'),
    ])
    const confirmed = await latest(offset)
    await stable()
    check(
      'FE4.receipt.refused',
      denied.status() === 405 &&
        valid(denied.request()) &&
        same(views, confirmed) &&
        transactions.length === 1 &&
        writes.length === 1,
      'Rust 实际拒绝 H114，回读两个目标与原记录一致。缺少可供变异的成功回执，不补造成功',
    )
    return
  }
  for (const [id, message, change] of variations(key)) {
    const before = transactions.length
    let original, delivered, offset, from
    await page.route(
      order,
      async (route) => {
        if (!valid(route.request())) return route.fallback()
        const r = await route.fetch({ maxRedirects: 0 })
        if (!r.ok()) return route.fulfill({ response: r })
        original = await r.json()
        delivered = structuredClone(original)
        change(delivered)
        offset = reads.length
        from = requests.length
        await route.fulfill({ response: r, json: delivered })
      },
      { times: 1 },
    )
    const [reply] = await Promise.all([
      page.waitForResponse(order),
      rows.first().locator('.thread-row').press('ArrowDown'),
    ])
    check(
      'FE4.receipt.wire.' + id,
      valid(reply.request()) &&
        reply.ok() &&
        stored(original) &&
        !same(original, delivered) &&
        same(delivered, await reply.json()),
      '实际 H114 成功，两目标作用域、修订及排名有效；只在交付给本页的副本注入本号规定的错误',
    )
    const confirmed = await latest(offset)
    const alert = page.getByText(message, { exact: false }).first()
    await alert.waitFor()
    await stable()
    check(
      id,
      same(confirmed, original) &&
        requests.slice(from).length === 2 &&
        transactions.length === before + 1 &&
        writes.length === 1 &&
        (await alert.isVisible()) &&
        (await rows.getByTitle('已置顶', { exact: true }).count()) === 2,
      '受控交付后提示「' +
        message +
        '」，两台设备各回读一次真实 H073，与服务原回执完全一致，撤下排序预览并恢复操作，不重放',
    )
    views = confirmed
  }
}
await pair(() => fixture(narrow, run))
