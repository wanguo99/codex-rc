// Preserve real time and native dispatches. Only the selected target's explicit
// scan is allowed. The touch gesture is synthesized on a touch-enabled viewport.
import { api, check, fixture, login, mode, narrow, origin, pair, password } from './registry_fixture.mjs'
import { signal } from './plan_fixture.mjs'
const targets = api + 'targets'
let endpoint, device
const permit = (q) =>
  q.method() === 'POST' &&
  q.url() === endpoint &&
  q.headers()['x-rc-device'] === device &&
  !Object.keys(q.postDataJSON()).length
const observe = async (condition) => {
  const end = performance.now() + 15000
  while (performance.now() < end) {
    if (await condition()) return
    await new Promise((resolve) => setTimeout(resolve, 80))
  }
  throw Error()
}
async function run(page, writes, activate) {
  const row = (name) =>
    page.locator('.thread-entry').filter({ has: page.getByText('alpha ' + name, { exact: true }) })
  const active = row('current'),
    cold = row('history')
  const running = active.locator('.thread-meta').filter({ hasText: '正在执行' })
  const scan = page.locator('.scan-button')
  const replies = [],
    requests = [],
    versions = []
  page.on('request', (q) => {
    if (q.url().endsWith('/scan')) requests.push(q)
  })
  page.on('response', (r) => {
    if (r.url().startsWith(targets)) replies.push(r)
  })
  page.on('websocket', (socket) =>
    socket.on('framereceived', ({ payload }) => {
      const f = JSON.parse(payload)
      if (f.type === 'targets.changed') versions.push(f.targets)
    }),
  )
  const initial = page.waitForResponse(targets)
  await page.goto(origin)
  device = (await login(page, 'admin', password, activate)).deviceId
  const target = (await (await initial).json()).items[0]
  const base = targets + '/' + encodeURIComponent(target.id)
  endpoint = base + '/scan'
  const live = base + '/active-threads'
  await running.waitFor()
  await cold.waitFor()
  const id = await active.getAttribute('data-thread-id')
  // During startup the active projection may precede native verification.
  // Inject the fault only after a complete snapshot, without skipping a
  // different target, a replaced epoch or a complete but empty catalog.
  let first, epoch
  let cursor = 0
  await observe(async () => {
    while (cursor < replies.length) {
      const response = replies[cursor++]
      if (response.url() !== live || !response.ok()) continue
      const projection = await response.json()
      epoch ??= projection.epoch
      if (!epoch || projection.targetId !== target.id || projection.epoch !== epoch)
        throw new Error('Active catalog scope changed before fault injection')
      if (projection.loadedComplete === false) continue
      first = projection
      return true
    }
    return false
  })
  await observe(() => versions.at(-1)?.[target.id]?.epoch === first.epoch)
  const version = () => versions.at(-1)?.[target.id]?.catalogRevision
  const initialVersion = version()
  check(
    'FE4.backoff.initial',
    !!id &&
      first.loadedIds.includes(id) &&
      first.loadedComplete &&
      target.manageable &&
      target.connectionState === 'online' &&
      !requests.length,
    '授权设备的同代次活跃目录完整，显示执行状态，未发起手动扫描',
  )
  const offset = replies.length
  await signal('fault')
  if (mode === 'rust') {
    let failed
    await observe(async () => {
      for (const r of replies.slice(offset).filter((r) => r.url() === targets && r.ok())) {
        const t = (await r.json()).items.find((t) => t.id === target.id)
        if (t && t.connectionState !== 'online') {
          failed = t
          return true
        }
      }
    })
    await running.waitFor({ state: 'detached' })
    check(
      'W08-126.offline',
      failed.connectionState === 'failed' &&
        !(await active.count()) &&
        !requests.length &&
        writes.length === 1,
      'Rust 在原生已加载会话的账号目录核验异常后撤下在线目标，未走同代次扫描退避，页面不再显示旧活跃行',
    )
    return
  }
  // Relative to the first invalid read. Keep the full 1 + 2 + 5 + 10 + 20 s
  // schedule, and let the driver verify each actual request timestamp.
  const stale = []
  function affected() {
    return replies.slice(offset).filter((r) => r.url() === live && r.ok())
  }
  await observe(async () => {
    for (const r of affected()) {
      const p = await r.json()
      if (!p.loadedComplete && p.epoch === first.epoch && !p.loadedIds.length) return true
    }
  })
  await new Promise((resolve) => setTimeout(resolve, 38500))
  await signal('stable')
  for (const r of affected()) stale.push(await r.json())
  check(
    'W08-126.degraded',
    version() > initialVersion &&
      versions.at(-1)[target.id].epoch === first.epoch &&
      stale.some((p) => p.epoch === first.epoch && !p.loadedComplete && !p.loadedIds.length) &&
      !stale.at(-1).loadedComplete &&
      (await cold.isVisible()) &&
      !requests.length &&
      writes.length === 1,
    '同代次自动扫描不完整，真实六次请求按 1、2、5、10、20 秒退避并降级；保留可核验历史，旧快照未被当作完整清单',
  )
  async function refresh(wait) {
    const begin = replies.length
    const sent = page.waitForRequest(endpoint)
    const result = page.waitForResponse(endpoint)
    sent.catch(() => {})
    result.catch(() => {})
    if (!narrow) await activate(scan)
    else
      await cold.locator('.thread-row').evaluate((el) => {
        const send = (type, clientY) => {
          const point = { identifier: 1, clientX: 180, clientY }
          const event = new Event(type, { bubbles: true, cancelable: true })
          Object.defineProperties(event, {
            touches: { value: type === 'touchend' ? [] : [point] },
            changedTouches: { value: [point] },
          })
          el.dispatchEvent(event)
        }
        send('touchstart', 90)
        send('touchmove', 180)
        send('touchend', 180)
      })
    const q = await sent
    let blocked = false
    if (wait) {
      if (narrow) await page.locator('.pull-refresh').filter({ hasText: '正在刷新' }).waitFor()
      blocked = narrow ? await page.locator('.pull-refresh .spinning').isVisible() : await scan.isDisabled()
      await signal('release')
    }
    const r = await result
    const data = await r.json()
    await running.waitFor()
    await observe(async () => {
      for (const t of replies.slice(begin).filter((r) => r.url() === live && r.ok())) {
        const p = await t.json()
        if (p.epoch === first.epoch && p.loadedComplete && p.loadedIds.includes(id)) return true
      }
    })
    if (narrow) await page.locator('.pull-refresh').waitFor({ state: 'detached' })
    return (
      permit(q) &&
      r.ok() &&
      data.targetId === target.id &&
      data.epoch === first.epoch &&
      data.total === 1 &&
      !data.unreadable &&
      (!wait || blocked)
    )
  }
  const resumed = await refresh(false)
  check(
    'W08-126.manual',
    resumed && requests.length === 1 && (await running.isVisible()) && (await cold.isVisible()),
    '手动扫描同一作用域重新核验，完整目录与执行状态恢复，未接入冷会话',
  )
  await signal('hold')
  const queued = await refresh(true)
  await signal('done')
  check(
    'W08-127',
    queued && requests.length === 2 && writes.length === 3 && (await running.isVisible()),
    '自动扫描在途时明确手动刷新，原生读取无并发；放行后 H078 确认当前代次并重新取得完整目录。撤权另见服务专项',
  )
}
await pair(() => fixture(narrow, run, permit))
