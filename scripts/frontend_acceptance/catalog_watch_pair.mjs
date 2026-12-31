// Two browser contexts share only the synthetic account. The private driver
// signals change the native loaded set; the browser never requests a scan.
import { api, check, fixture, login, narrow, origin, pair, password } from './registry_fixture.mjs'
import { signal } from './plan_fixture.mjs'
const pages = new Set()
const clients = new Set()
let shared, epoch, active, history
const observe = async (condition) => {
  const end = performance.now() + 14000
  while (performance.now() < end) {
    if (await condition()) return
    await new Promise((resolve) => setTimeout(resolve, 60))
  }
  throw Error()
}
async function open(page, writes, activate, returning = false) {
  const row = (name) =>
    page.locator('.thread-entry').filter({ has: page.getByText('alpha ' + name, { exact: true }) })
  const current = row('current'),
    saved = row('history')
  const snapshots = [],
    versions = [],
    sockets = []
  page.on('websocket', (socket) => {
    sockets.push(socket)
    socket.on('framereceived', ({ payload }) => {
      const f = JSON.parse(payload)
      if (f.type === 'targets.changed' && f.schemaVersion === 2) versions.push(f.targets)
    })
  })
  page.on('response', (r) => {
    if (r.url().endsWith('/active-threads') && r.ok()) snapshots.push(r)
  })
  const targets = page.waitForResponse(api + 'targets')
  await page.goto(origin)
  const { deviceId } = await login(page, 'admin', password, activate)
  const target = (await (await targets).json()).items[0]
  await current.waitFor()
  await saved.waitFor()
  const id = await current.getAttribute('data-thread-id'),
    cold = await saved.getAttribute('data-thread-id')
  const projection = async (wanted, offset = 0) => {
    let seen = offset
    let result
    await observe(async () => {
      for (; seen < snapshots.length; seen++) {
        const r = snapshots[seen]
        const body = await r.json()
        if (
          r.url() === api + 'targets/' + encodeURIComponent(target.id) + '/active-threads' &&
          r.request().headers()['x-rc-device'] === deviceId &&
          body.targetId === target.id &&
          body.loadedComplete === true &&
          body.loadedIds.length === wanted.length &&
          wanted.every((key) => body.loadedIds.includes(key))
        ) {
          result = body
          return true
        }
      }
    })
    const live = wanted.includes(id),
      formerlyCold = wanted.includes(cold)
    await current
      .locator('.thread-meta')
      .filter({ hasText: live ? '正在执行' : '未加载' })
      .waitFor()
    await saved
      .locator('.thread-meta')
      .filter({ hasText: formerlyCold ? '空闲' : '未加载' })
      .waitFor()
    return result
  }
  const live = await projection([returning ? cold : id])
  const version = () => versions.at(-1)?.[target.id]
  await observe(() => version()?.epoch === live.epoch)
  if (!shared) {
    shared = target.id
    epoch = live.epoch
    active = id
    history = cold
  }
  const scoped = () =>
    writes.length === 1 &&
    writes[0] === api + 'auth/login' &&
    sockets.length === 1 &&
    !sockets[0].isClosed() &&
    versions.length > 0 &&
    Object.keys(versions.at(-1)).length === 1 &&
    version()?.epoch === epoch &&
    Number.isSafeInteger(version()?.revision)
  const firstValid =
    target.id === shared &&
    epoch === live.epoch &&
    !!id &&
    !!cold &&
    !!epoch &&
    target.manageable &&
    target.connectionState === 'online' &&
    !!deviceId &&
    !clients.has(deviceId) &&
    active === id &&
    history === cold &&
    active !== history &&
    scoped()
  clients.add(deviceId)
  pages.add(page)
  check(
    'FE4.watch.client.' + clients.size,
    firstValid,
    '独立设备登录同一合成账号，只有一个工作台 WSS，真实版本快照和 H052 目录目标及代次一致',
  )
  async function transition(step, wanted) {
    const last = version()
    const offset = snapshots.length
    await step
    const data = await projection(wanted, offset)
    await observe(() => version().catalogRevision > last.catalogRevision)
    return data.epoch === epoch && data.threads.length === wanted.length && scoped()
  }
  return { scoped, transition, live }
}
async function run(page, writes, activate) {
  const first = await open(page, writes, activate)
  await signal('one')
  await fixture(narrow, async (peer, peerWrites, tap) => {
    const second = await open(peer, peerWrites, tap)
    await signal('peer')
    check(
      'W08-124',
      clients.size === 2 && first.scoped() && second.scoped(),
      '同一账号两台设备共享已核验目标集，第二个工作台未重复接入会话，页面均未发出手动扫描',
    )
    const ready = Promise.withResolvers()
    const tasks = [first, second].map((client) => client.transition(ready.promise, [active, history]))
    await signal('load')
    ready.resolve()
    const loaded = await Promise.all(tasks)
    await signal('loaded')
    check(
      'W08-125.loaded',
      loaded.every(Boolean),
      '一次原生唤醒后两个工作台目录版本推进，实际活跃目录与页面仅加入当前账号核验过的一行，另一原生编号不接入',
    )
  })
  const ready = Promise.withResolvers()
  const changed = first.transition(ready.promise, [active])
  await signal('leave')
  ready.resolve()
  const left = await changed
  await signal('unloaded')
  check(
    'W08-125.unloaded',
    left && first.scoped(),
    '另一设备离开后仍能接收原生卸载，活跃目录收回已卸载行，历史保留为未加载',
  )
}
await pair(async () => {
  await fixture(narrow, run)
  const start = performance.now()
  await signal('quiet')
  check(
    'W08-128.stopped',
    performance.now() - start >= 6000 &&
      clients.size === 2 &&
      pages.size === 2 &&
      Array.from(pages).every((p) => p.isClosed()),
    '两个页面已关闭，清理后连续 5.6 秒没有新增扫描或接入',
  )
  await fixture(narrow, async (page, writes, activate) => {
    const { scoped, live } = await open(page, writes, activate, true)
    await signal('again')
    check(
      'W08-129',
      scoped() &&
        clients.size === 3 &&
        pages.size === 3 &&
        live.targetId === shared &&
        live.epoch === epoch &&
        live.threads.length === 1 &&
        live.threads[0].id === history,
      '重新接入只核验当前已加载集合，旧行仅留未加载历史，不重新接入已移除编号',
    )
  })
})
