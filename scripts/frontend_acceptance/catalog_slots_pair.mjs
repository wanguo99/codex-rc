import { isDeepStrictEqual as same } from 'node:util'
import { engine } from '../../frontend/tests/fixture-browser.mjs'
import { sessionFilter } from '../../frontend/tests/session-filter.mjs'
import { api, check, fixture, login, mode, narrow, origin, pair, password } from './registry_fixture.mjs'

const rust = mode === 'rust',
  cdp = engine === 'chromium'
const order = api + 'session-order',
  prefs = (id) => api + 'targets/' + encodeURIComponent(id) + '/preferences'
let device, expect
const permit = (q) =>
  q.url() === order &&
  q.method() === 'PATCH' &&
  q.headers()['x-rc-device'] === device &&
  expect(q.postDataJSON())
async function move(page, rows) {
  const source = await rows.first().locator('.thread-text').boundingBox()
  const dest = await rows.nth(1).locator('.thread-row').boundingBox()
  const x = source.x + 12,
    from = source.y + 10,
    to = dest.y + dest.height - 10
  if (!cdp) {
    // Playwright has no multi-step touch input on these engines. Exercise a
    // real pointer on the same viewport without counting it as a long press.
    await page.mouse.move(x, from)
    await page.mouse.down()
    await page.mouse.move(x, to, { steps: 12 })
    await page.mouse.up()
    return
  }
  const session = await page.context().newCDPSession(page)
  const touch = (type, y) =>
    session.send('Input.dispatchTouchEvent', { type, touchPoints: y ? [{ x, y, id: 1 }] : [] })
  try {
    await touch('touchStart', from)
    await page.locator('.session-dragging').waitFor()
    await page.locator('.drag-preview').waitFor()
    await touch('touchMove', to)
    await page.waitForFunction(
      (y) => document.querySelector('[data-drag-slot]')?.getBoundingClientRect().top > y,
      from,
    )
    await touch('touchEnd')
  } finally {
    await session.detach()
  }
}
async function run(page, writes, activate) {
  const starting = page.waitForResponse(api + 'targets')
  const reads = []
  page.on('response', (r) => {
    if (r.request().method() === 'GET' && r.url().endsWith('/preferences')) reads.push(r)
  })
  const rows = page.locator('.thread-entry')
  const titles = rows.locator('.session-title-text')
  const row = (name) => rows.filter({ has: page.getByText(name, { exact: true }) })
  const raw = (name) => row(name).getAttribute('data-thread-id')
  const pinned = rows.getByTitle('已置顶', { exact: true })
  const sort = page.getByLabel('会话排序', { exact: true })
  const settle = async (names) => {
    await page.waitForFunction((expected) => {
      const list = Array.from(
        document.querySelectorAll('.thread-entry .session-title-text'),
        (x) => x.textContent,
      )
      return expected.length === list.length && expected.every((name, i) => list[i] === name)
    }, names)
  }
  await page.goto(origin)
  device = (await login(page, 'admin', password, activate)).deviceId
  const targets = (await (await starting).json()).items
  const id = (label) => targets.find((t) => t.label === label).id
  const alpha = id('alpha'),
    beta = id('beta')
  const read = async (from, t) => {
    const u = prefs(t),
      r = reads.slice(from).find((r) => r.url() === u) ?? (await page.waitForResponse(u))
    if (!r.ok() || r.request().headers()['x-rc-device'] !== device) throw Error()
    return r.json()
  }
  const views = await Promise.all([read(0, alpha), read(0, beta)])
  await rows.nth(narrow ? 3 : 4).waitFor()
  const first = await raw('alpha current'),
    middle = await raw('alpha history')
  const by = (t, items) => items.find((v) => v.targetId === t)
  const valid = (group, positions) => {
    const v = group && by(group.targetId, views)
    return (
      v &&
      group.connectionEpoch === v.epoch &&
      group.scope === v.scope &&
      group.revision === 1 &&
      same(group.positions, positions)
    )
  }
  check(
    'FE4.slots.initial',
    first === (await raw('beta current')) &&
      middle === (await raw('beta history')) &&
      views.every((v) => v.writable && v.scope && v.epoch && !v.manualRanks) &&
      writes.length === 1,
    '通过同账号临时设备写入已有偏好，两台设备共享原始会话编号，初始均没有手动排名',
  )
  if (narrow) {
    await sort.selectOption('title-asc')
    const initial = ['alpha current', 'beta current', 'alpha history', 'beta history']
    await settle(initial)
    check(
      'FE4.slots.pins',
      (await pinned.count()) === 2 &&
        views.every((v) => same(v.data.pins, [first])) &&
        (await page.evaluate(() => document.visibilityState === 'visible')),
      '手机前台列表首两行同号但分属两个目标，各自只有一条已置顶',
    )
    expect = (body) =>
      body.pinned &&
      body.targets.length === 2 &&
      valid(by(alpha, body.targets), { [first]: 1 }) &&
      valid(by(beta, body.targets), { [first]: 0 })
    const [reply] = await Promise.all([page.waitForResponse(order), move(page, rows)])
    const desired = rust ? initial : ['beta current', 'alpha current', 'alpha history', 'beta history']
    const data = rust ? null : await reply.json()
    const saved = rust
      ? reply.status() === 405
      : reply.ok() &&
        [alpha, beta].every((t, index) => {
          const v = by(t, data)
          return v.revision === 2 && same(v.data.pins, [first]) && same(v.manualRanks, { [first]: 1 - index })
        })
    const sortAfter = rust ? 'title-asc' : 'manual'
    await settle(desired)
    const offset = reads.length
    await page.reload()
    await settle(desired)
    const persisted = await Promise.all([read(offset, alpha), read(offset, beta)])
    check(
      cdp ? (rust ? 'W09-201.blocked' : 'W09-201') : 'FE4.slots.pointer',
      saved &&
        permit(reply.request()) &&
        persisted.every((v) => same(v, by(v.targetId, rust ? views : data))) &&
        (await pinned.count()) === 2 &&
        (await sort.inputValue()) === sortAfter &&
        writes.length === 2,
      (cdp ? 'Chromium 从文字长按并拖至另一目标已置顶行' : '同窄屏以浏览器鼠标拖动已置顶行，未计长按') +
        (rust
          ? '，H114 拒绝，重载保留原顺序和两项置顶'
          : '，H114 一次交换两项已置顶记录，未改变置顶，重载保持手动排序'),
    )
    return
  }
  const last = await raw('alpha last')
  await sort.selectOption('manual')
  const target = sessionFilter(page, 'device'),
    state = sessionFilter(page, 'status')
  const initial = ['alpha current', 'alpha history', 'alpha last']
  await target.selectOption(alpha)
  await settle(initial)
  await state.selectOption('active')
  await settle([initial[0], initial[2]])
  check(
    'FE4.slots.filtered',
    same(views[0].data.manualOrder, [first, middle, last]) &&
      (await titles.count()) === 2 &&
      !(await row('alpha history').count()),
    '旧手动顺序三项，状态筛选后中间未加载的会话不可见',
  )
  expect = (body) =>
    !body.pinned &&
    body.targets.length === 1 &&
    body.targets[0].targetId === alpha &&
    valid(body.targets[0], { [last]: 0, [first]: 1 })
  const [reply] = await Promise.all([
    page.waitForResponse(order),
    rows.first().locator('.thread-row').press('ArrowDown'),
  ])
  const desired = rust ? initial : initial.slice().reverse()
  const result = rust ? views[0] : (await reply.json())[0]
  await settle([desired[0], desired[2]])
  await state.selectOption('all')
  await target.selectOption(alpha)
  await settle(desired)
  const offset = reads.length
  await page.reload()
  await target.selectOption(alpha)
  await settle(desired)
  const a = await read(offset, alpha),
    b = await read(offset, beta)
  check(
    rust ? 'W09-207.blocked' : 'W09-207',
    permit(reply.request()) &&
      writes.length === 2 &&
      same(a, result) &&
      same(b, views[1]) &&
      (rust
        ? reply.status() === 405
        : reply.ok() &&
          a.revision === 2 &&
          same(a.data.manualOrder, [last, middle, first]) &&
          same(a.manualRanks, { [last]: 0, [first]: 1 })),
    rust
      ? '筛选后方向键重排，Rust H114 拒绝，清除筛选与重载均保留三个旧位置及其他目标的同号记录'
      : '方向键仅提交可见两项，中间旧位置未变，仅参与项有新排名。清除筛选与重载均未重写，其他目标同号记录不变',
  )
}
await pair(() => fixture(narrow, run, permit))
