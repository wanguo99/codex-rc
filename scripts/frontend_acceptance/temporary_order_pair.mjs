// One browser sees two authorized synthetic targets with matching native IDs.
// Beta starts without a verified account and later reports a synthetic login
// on account/read. No account notification, private identifiers or credential change.
import { appendFile } from 'node:fs/promises'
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
        requests = []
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
      const verified = ref(rows.get('alpha history').target)
      const temporary = ref(rows.get('beta history').target)
      allow = (q) => {
        if (q.method() !== 'PATCH' || q.url() !== orderUrl || q.headers()['x-rc-device'] !== deviceId)
          return false
        const body = q.postDataJSON()
        const [v] = body.targets
        return (
          body.targets.length === 1 &&
          v.targetId === verified.targetId &&
          v.connectionEpoch === verified.epoch &&
          v.scope === verified.scope &&
          v.revision === verified.revision &&
          same(
            Object.keys(v.positions).sort(),
            list
              .map((r) => r.id)
              .filter((id, i, a) => a.indexOf(id) === i)
              .sort(),
          )
        )
      }
      check(
        'FE4.temporary.open',
        targets.length === 2 &&
          rows.size === 4 &&
          new Set(list.map((x) => x.id)).size === 2 &&
          views.every((v) => v.epoch && v.revision === 0) &&
          !temporary.writable &&
          !temporary.scope &&
          temporary.targetId !== verified.targetId &&
          verified.writable &&
          !!verified.scope &&
          writes.length === 1,
        '两台授权目标各有两个会话，原始编号在两台设备中相同，只有 alpha 有可写偏好',
      )
      await run({
        page,
        writes,
        activate,
        deviceId,
        targets,
        views,
        rows,
        readings,
        requests,
        verified,
        temporary,
      })
    },
    (q) => allow?.(q),
  )
}
async function run({ page, writes, activate, deviceId, rows, requests, readings, verified, temporary }) {
  const row = (title) => entries(page).filter({ has: page.getByText(title, { exact: true }) })
  const a = 'alpha current',
    b = 'alpha history',
    c = 'beta current',
    d = 'beta history'
  const pinned = row(d).getByTitle('已置顶')
  const timed = performance.now()
  await sort(page).selectOption('title-asc')
  await next(
    async () =>
      same(await names(page), [a, b, c, d]) && (await page.locator('.row-reorderable').count()) === 4,
  )
  const submitted = () => requests.filter((r) => r.method() === 'PATCH')
  const selected = async (title) => row(title).locator('.thread-row').press('ArrowDown')
  await selected(b)
  const preview = [a, c, b, d]
  await page.getByText('手动排序仅在本次连接中保留。', { exact: true }).first().waitFor()
  await next(async () => same(await names(page), preview))
  check(
    'W09-209',
    writes.length === 1 && !submitted().length && (await sort(page).inputValue()) === 'manual',
    '在临时 beta 与已核验 alpha 混排时按 ArrowDown，两台设备均不提交修改，页面只显示本次顺序和临时提示',
  )
  await sessionFilter(page, 'device').selectOption(verified.targetId)
  await next(async () => same(await names(page), [a, b]))
  const changing = page.waitForResponse(orderUrl)
  changing.catch(() => undefined)
  await selected(a)
  const r = await changing
  const body = r.request().postDataJSON()
  const data = await r.json().catch(() => null)
  await next(async () => (await page.locator('.row-reorderable').count()) === 2)
  await sessionFilter(page, 'status').selectOption('all')
  await next(async () => (await entries(page).count()) === 4)
  const updated = [b, c, a, d]
  check(
    'W09-211' + (rust ? '.blocked' : ''),
    body.targets.length === 1 &&
      body.targets[0].targetId === verified.targetId &&
      same(body.targets[0].positions, { [rows.get(b).id]: 0, [rows.get(a).id]: 1 }) &&
      submitted().length === 1 &&
      (rust
        ? r.status() === 405 && same(await names(page), preview)
        : r.ok() &&
          data.length === 1 &&
          data[0].targetId === verified.targetId &&
          data[0].revision === 1 &&
          same(await names(page), updated)),
    '筛选 alpha 后再次排序，仅向已核验设备提交可见项，隐藏 beta 的临时位置不动。' +
      (rust ? 'Rust H114 405，原预览未改' : 'Python 本目标修订递增，展开后只交换可见排名'),
  )
  await activate(row(d).locator('.row-more'))
  await activate(button(row(d), '置顶'))
  await pinned.waitFor()
  check(
    'W09-098',
    !temporary.writable &&
      !temporary.scope &&
      !temporary.data.pins.length &&
      submitted().length === 1 &&
      submitted().every((q) => q.url() === orderUrl) &&
      (await names(page))[0] === d &&
      !(await row(b).getByTitle('已置顶').count()),
    'beta 没有可写原生账号，置顶仅在当前连接中生效，未发 H074，同编号的 alpha 历史行未置顶',
  )
  // Wait for Python’s account cache. An explicit search rechecks
  // the existing authorized catalog without opening a thread or sending a task.

  const mark = readings.length
  const url = prefs(temporary.targetId)
  await appendFile(process.env.FE4_ANNOUNCE_MARKER, '.')
  if (!rust) await wait(Math.max(0, 32600 - (performance.now() - timed)))
  if (!narrow) await activate(button(page, '搜索会话'))
  const lookup = page.getByRole('textbox', { name: '搜索会话', exact: true })
  await lookup.fill('a')
  await lookup.press('Enter')
  if (!rust) {
    await next(() => readings.slice(mark).some((r) => r.url() === url && r.ok()))
    const confirmed = readings.slice(mark).findLast((r) => r.url() === url && r.ok())
    await pinned.waitFor({ state: 'detached' })
    await next(async () => same((await names(page)).slice(0, 2), [b, a]))
    const fresh = await confirmed.json()
    check(
      'W09-212',
      fresh.targetId === temporary.targetId &&
        fresh.epoch === temporary.epoch &&
        fresh.writable &&
        !!fresh.scope &&
        fresh.revision === 0 &&
        fresh.data.pins.length === 0 &&
        !(await pinned.count()) &&
        submitted().length === 1 &&
        same((await names(page)).slice(0, 2), [b, a]),
      '临时设备随后读到可核验的原生登录，同一连接读取服务端偏好，临时置顶与混排被清除，未自动上传旧选择',
    )
  } else {
    await next(
      async () => !(await row(c).count()) && !(await row(d).count()) && (await entries(page).count()) === 2,
    )
    const inactive = await page.evaluate(
      async ({ url, id, target }) => {
        const r = await fetch(url, { headers: { 'x-rc-device': id } })
        const t = await r.json()
        return r.ok && t.targetId === target && t.state === 'failed' && !t.connectionEpoch
      },
      { url: url.replace('/preferences', '/status'), id: deviceId, target: temporary.targetId },
    )
    check(
      'W09-212.blocked',
      inactive && submitted().length === 1 && !(await row(c).count()) && !(await row(d).count()),
      'Rust 检出原生登录变化后旧代次不可用，不复用旧偏好写入',
    )
  }
}
await pair(() => device(run))
