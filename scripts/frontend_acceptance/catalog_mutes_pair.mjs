import { isDeepStrictEqual as same } from 'node:util'
import {
  api,
  button,
  check,
  fixture,
  login,
  mode,
  narrow,
  origin,
  pair,
  password,
} from './registry_fixture.mjs'

const appearance = api + 'appearance'
async function device(run) {
  let allow = () => false
  await fixture(
    narrow,
    async (page, writes, activate) => {
      const frames = [],
        reads = []
      const initial = page.waitForResponse(api + 'targets')
      const settings = page.waitForResponse(appearance)
      page.on('websocket', (ws) =>
        ws.on('framereceived', ({ payload }) => {
          const value = JSON.parse(payload)
          if (value.type === 'mutes.changed') frames.push(value)
        }),
      )
      page.on('response', (r) => {
        if (r.url() === appearance && r.request().method() === 'GET') reads.push(r)
      })
      await page.goto(origin)
      const { deviceId } = await login(page, 'admin', password, activate)
      const target = (await (await initial).json()).items[0].id
      const initialSettings = await (await settings).json()
      const row = (name) =>
        page.locator('.thread-entry').filter({ has: page.getByText('alpha ' + name, { exact: true }) })
      const bell = (name) => row(name).locator('[aria-label="已勿扰"]')
      const pin = async (name, state) => bell(name).waitFor({ state: state ? 'attached' : 'detached' })
      const ref = async (name) => ({ target, threadId: await row(name).getAttribute('data-thread-id') })
      const saved = await ref('history'),
        live = await ref('current')
      const mute = async (name, prev, items) => {
        allow = (q) => {
          if (q.url() !== appearance || q.method() !== 'PUT' || q.headers()['x-rc-device'] !== deviceId)
            return false
          const b = q.postDataJSON()
          return b.revision === prev.revision && same(b.settings.mutedSessions, items)
        }
        await activate(row(name).locator('.row-more'))
        const control = button(
          row(name),
          items.some((x) => same(x, name === 'current' ? live : saved)) ? '勿扰' : '取消勿扰',
        )
        const [r] = await Promise.all([
          page.waitForResponse((r) => r.url() === appearance && r.request().method() === 'PUT'),
          activate(control),
        ])
        if (!allow(r.request())) throw Error()
        allow = () => false
        if (mode === 'rust') return r
        const result = await r.json()
        if (!r.ok() || result.revision !== prev.revision + 1 || !same(items, result.settings.mutedSessions))
          throw Error()
        await pin(
          name,
          items.some((x) => same(x, name === 'current' ? live : saved)),
        )
        return result
      }
      await page.waitForLoadState('networkidle')
      await run({ page, writes, deviceId, frames, reads, initialSettings, bell, pin, mute, saved, live })
    },
    (q) => allow(q),
  )
}
async function observe(fn) {
  const deadline = performance.now() + 8500
  while (performance.now() < deadline) {
    if (fn()) return
    await new Promise((r) => setTimeout(r, 40))
  }
  throw Error()
}
async function run(a, b) {
  const initial = a.initialSettings
  check(
    'FE4.mute.start',
    a.deviceId !== b.deviceId &&
      same(a.saved, b.saved) &&
      same(a.live, b.live) &&
      same(initial, b.initialSettings) &&
      a.writes.length === 1 &&
      b.writes.length === 1 &&
      !(await b.bell('history').count()),
    '同一临时登录主体的两个独立设备，两个会话可见，尚无静音标记',
  )
  const n = b.frames.length,
    offset = b.reads.length
  const one = await a.mute('history', initial, [a.saved])
  if (mode === 'rust') {
    const [r] = await Promise.all([b.page.waitForResponse(appearance), b.page.reload()])
    check(
      'W09-093.blocked',
      one.status() === 422 &&
        r.ok() &&
        same(await r.json(), initial) &&
        b.frames.length === n &&
        !(await b.bell('history').count()) &&
        a.writes.length === 2 &&
        b.writes.length === 1,
      'Rust 拒绝主线 H016，另一设备重载 H015 与修改前相同，未触发跨设备成功修订',
    )
    return
  }
  await b.pin('history', true)
  const revisions = () => b.frames.slice(n)
  const active = async () => (await b.bell('history').isVisible()) && !(await b.bell('current').count())
  check(
    'W09-093.first',
    same(await b.reads.at(-1).json(), one) &&
      (await active()) &&
      revisions().at(-1)?.revision === one.revision,
    '第一端明确设置未加载行勿扰，观察端通过修订自行读回同一保存值并只标记该行',
  )
  let delayed
  const release = Promise.withResolvers()
  // Keep interception installed until context teardown. The observer may
  // issue its next read before Playwright finishes removing a one-shot route.
  let used = false
  await b.page.route(appearance, async (route) => {
    if (used) return route.fallback()
    used = true
    const req = route.request()
    if (req.method() !== 'GET' || req.headers()['x-rc-device'] !== b.deviceId) return route.fallback()
    delayed = await route.fetch({ maxRedirects: 0 })
    await release.promise
    await route.fulfill({ response: delayed })
  })
  const two = await a.mute('current', one, [a.saved, a.live])
  await observe(() => revisions().some((f) => f.revision === two.revision))
  await observe(() => delayed)
  const three = await a.mute('history', two, [a.live])
  await observe(() => revisions().some((f) => f.revision === three.revision))
  const retained = await active()
  release.resolve()
  await b.pin('current', true)
  await b.pin('history', false)
  const snapshots = await Promise.all(b.reads.slice(offset).map((r) => r.json()))
  check(
    'W09-093.reconcile',
    retained &&
      delayed.ok() &&
      same(await delayed.json(), two) &&
      same(snapshots, [one, two, three]) &&
      same(
        revisions(),
        [one, two, three].map((v) => ({ type: 'mutes.changed', schemaVersion: 2, revision: v.revision })),
      ) &&
      a.writes.length === 4 &&
      b.writes.length === 1,
    '第二次 H015 真实响应暂扣时第三个修订到达，仍显示原有勿扰。依次交付后再读一次，最终仅保留当前行。变更帧只有类型、版本和修订',
  )
}
await pair(() => device((a) => device((b) => run(a, b))))
