// Delay only browser delivery or dispatch. Every response comes from the isolated service.
import { api, narrow, password, origin, login, fixture, pair, check } from './registry_fixture.mjs'
const list = api + 'targets'
const gate = () => {
  let release
  const pending = new Promise((resolve) => {
    release = resolve
  })
  return { release, pending }
}
async function run(page, writes, activate) {
  // This case measures explicit pagination, not recovery of an interrupted
  // page. Deliver the initial real workbench map before the first target list
  // so its catch-up refresh cannot cancel a cursor read between clicks.
  const versions = gate()
  page.on('websocket', (socket) => {
    socket.on('framereceived', ({ payload }) => {
      const event = JSON.parse(payload)
      if (event.type === 'targets.changed' && event.schemaVersion === 2) versions.release()
    })
  })
  await page.route(
    list,
    async (route) => {
      await versions.pending
      await route.fallback()
    },
    { times: 1 },
  )
  const history = gate()
  const advance = gate()
  const requests = []
  const activeResponses = new Map()
  const firstResponses = new Map()
  // A workbench snapshot can refresh the first page between waiting for its
  // button and dispatching the next request. Keep the issued opaque cursors
  // for that target, limited to responses received before the dispatch.
  const issued = new Map()
  const before = new Map()
  const fields = (url) => new URL(url).searchParams
  const first = new RegExp('/api/v2/targets/[^/]+/threads\\?')
  const active = new RegExp('/api/v2/targets/[^/]+/active-threads$')
  const identity = (res) => decodeURIComponent(new URL(res.url()).pathname.split('/').at(-2))
  const response = (resp) => {
    if (resp.status() !== 200) return
    if (active.test(resp.url())) activeResponses.set(identity(resp), resp)
    if (first.test(resp.url()) && !fields(resp.url()).has('cursor')) {
      const target = identity(resp)
      firstResponses.set(target, resp)
      if (!issued.has(target)) issued.set(target, [])
      issued.get(target).push(resp)
    }
  }
  page.on('response', response)
  await page.route(first, async (route) => {
    const url = route.request().url()
    requests.push(url)
    const cursor = fields(url).has('cursor')
    if (cursor) before.set(url, [...(issued.get(identity(route.request())) ?? [])])
    if (cursor && requests.filter((s) => fields(s).has('cursor')).length === 1) await advance.pending
    if (!cursor) await history.pending
    await route.fallback()
  })
  try {
    await page.goto(origin)
    const initial = page.waitForResponse(list)
    await login(page, 'admin', password, activate)
    const targets = (await (await initial).json()).items
    check(
      'W08-001',
      targets.length === 2 &&
        targets.every((t) => t.manageable && t.connectionState === 'online') &&
        new Set(targets.map((t) => t.id)).size === 2,
      '两个有管理权限的在线目标',
    )
    const row = (label, name) =>
      page.locator('.thread-entry').filter({ has: page.getByText(label + ' ' + name, { exact: true }) })
    const more = (label) => page.getByRole('button', { name: new RegExp('加载更多会话.*' + label) })
    const live = []
    for (const t of targets) {
      const current = row(t.label, 'current')
      await current.waitFor()
      const projection = await activeResponses.get(t.id).json()
      const id = await current.getAttribute('data-thread-id')
      const key = await current.getAttribute('data-session-key')
      live.push({ t, id, key, epoch: projection.epoch })
      check(
        'W08-010',
        firstResponses.size === 0 &&
          projection.targetId === t.id &&
          projection.epoch &&
          projection.loadedIds.includes(id) &&
          !projection.nextCursor &&
          !(await row(t.label, 'history').count()),
        '历史仍未响应时，活跃目录中的已加载行已经显示',
      )
    }
    check(
      'W08-019',
      live[0].id === live[1].id && !!live[0].key && live[0].key !== live[1].key,
      '原始会话号相同，两目标行键不同且同时可见',
    )
    history.release()
    for (const { t, epoch, id } of live) {
      await row(t.label, 'history').waitFor()
      const res = firstResponses.get(t.id)
      const q = fields(res.url())
      const data = await res.json()
      check(
        'W08-014',
        q.get('limit') === '30' &&
          q.get('search') === '' &&
          q.get('archived') === 'false' &&
          !q.has('cursor') &&
          data.epoch === epoch &&
          data.targetId === t.id,
        '每个设备普通目录首页显式请求 30 行，不发送游标',
      )
      check(
        'W08-015',
        data.threads.some((row) => row.id === id) &&
          data.loadedIds.includes(id) &&
          (await row(t.label, 'current').count()) === 1 &&
          !!data.nextCursor,
        '历史与活跃目录交叠后保留单行和目录游标',
      )
      await more(t.label).waitFor()
      check(
        'W08-057',
        (await more(t.label).isEnabled()) &&
          !(await row(t.label, 'second').count()) &&
          !requests.some((s) => fields(s).has('cursor')),
        '保留按目标标记的续页按钮，未提前请求第二页',
      )
    }
    for (const [index, { t, epoch, key }] of live.entries()) {
      const path = list + '/' + encodeURIComponent(t.id) + '/threads?'
      const next = page.waitForResponse(
        (res) => res.url().startsWith(path) && fields(res.url()).has('cursor'),
      )
      const control = more(t.label)
      await activate(control)
      if (!index) {
        await page.locator('.reader-row[aria-busy="true"]').waitFor()
        check(
          'W08-062',
          (await control.isDisabled()) && (await more(live[1].t.label).isEnabled()),
          '请求未完成时，仅当前目标的按钮繁忙且禁用',
        )
        advance.release()
      }
      const res = await next
      const data = await res.json()
      const q = fields(res.url())
      const issuedHere = await Promise.all(
        before.get(res.url()).map(async (response) => {
          const page = await response.json()
          const query = fields(response.url())
          return (
            page.targetId === t.id &&
            page.epoch === epoch &&
            !!page.nextCursor &&
            page.nextCursor === q.get('cursor') &&
            ['limit', 'search', 'archived'].every((name) => query.get(name) === q.get(name))
          )
        }),
      )
      check(
        narrow ? 'W08-059' : 'W08-058',
        res.ok() &&
          issuedHere.some(Boolean) &&
          q.get('limit') === '30' &&
          q.get('search') === '' &&
          q.get('archived') === 'false' &&
          data.targetId === t.id &&
          data.epoch === epoch,
        '沿用该目标首页的查询、代次、页大小和游标',
      )
      await row(t.label, 'second').waitFor()
      await control.waitFor({ state: 'detached' })
      check(
        'W08-063',
        !data.nextCursor &&
          (await row(t.label, 'history').count()) === 1 &&
          (await row(t.label, 'current').getAttribute('data-session-key')) === key &&
          requests.filter((s) => s.startsWith(path) && fields(s).has('cursor')).length === 1,
        '续页去重，保留原活跃行键，末页不再提供续页',
      )
    }
    check(
      'FE4.catalog',
      (await page.locator('.thread-entry').count()) === 6 && writes.length === 1,
      '两组各三条，除登录外没有写请求',
    )
  } finally {
    versions.release()
    history.release()
    advance.release()
  }
}
await pair(() => fixture(narrow, run))
