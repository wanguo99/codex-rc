// Two independently authenticated workspaces. A gate can delay one dispatch, or hold a
// genuine device-bound GET response intact. No fabricated errors or write receipts.
import { isDeepStrictEqual as same } from 'node:util'
import {
  api,
  mode,
  narrow,
  password,
  origin,
  button,
  login,
  fixture,
  pair,
  check,
} from './registry_fixture.mjs'

const appearance = api + 'appearance'
const prefs = /\/api\/v2\/targets\/[^/]+\/preferences$/
const rust = mode === 'rust'
const rows = (page) => {
  const entry = (name) =>
    page.locator('.thread-entry').filter({ has: page.getByText('alpha ' + name, { exact: true }) })
  return { saved: entry('history'), live: entry('current') }
}
const watch = (page, url, method) =>
  page.waitForResponse((r) => r.url() === url && r.request().method() === method)
const pin = (entry) => entry.getByTitle('已置顶', { exact: true })
const bell = (entry) => entry.locator('[aria-label="已勿扰"]')

async function hold(page, path, method) {
  const paused = Promise.withResolvers(),
    release = Promise.withResolvers(),
    finished = Promise.withResolvers()
  let used = false
  const handler = async (route) => {
    const req = route.request()
    if (used || req.method() !== method || !req.url().startsWith(api)) return route.fallback()
    used = true
    try {
      if (method === 'GET') {
        const response = await route.fetch({ maxRedirects: 0 })
        paused.resolve(response)
        await release.promise
        await route.fulfill({ response })
      } else {
        paused.resolve(req)
        await release.promise
        await route.fallback()
      }
      finished.resolve()
    } catch (e) {
      paused.reject(e)
      finished.reject(e)
    }
  }
  await page.route(path, handler)
  return {
    paused: paused.promise,
    release: async () => {
      release.resolve()
      await finished.promise
    },
  }
}

async function delayed(page, writes, activate) {
  const { saved, live } = rows(page)
  await page.addInitScript(() => {
    window.listProgress = { loading: 0, revealed: 0 }
    new MutationObserver(() => {
      const times = window.listProgress
      if (
        !times.loading &&
        [...document.querySelectorAll('.thread-list [role="status"]')].some(
          (n) => n.textContent.trim() === 'alpha · 正在加载会话…' && n.getClientRects().length,
        )
      )
        times.loading = performance.now()
      if (!times.revealed && document.querySelector('.thread-entry')?.getClientRects().length)
        times.revealed = performance.now()
    }).observe(document, { childList: true, subtree: true, characterData: true })
  })
  await page.goto(origin)
  let started = 0
  page.on('request', (r) => {
    if (prefs.test(r.url()) && !started) started = performance.now()
  })
  const first = await hold(page, prefs, 'GET')
  const initial = page.waitForResponse(api + 'targets')
  const { deviceId } = await login(page, 'admin', password, activate)
  const target = (await (await initial).json()).items[0]
  const url = api + 'targets/' + encodeURIComponent(target.id) + '/preferences'
  const result = await first.paused
  const snapshot = await result.json()
  const notice = page.getByText('alpha · 会话偏好读取超时', { exact: true })
  await saved.waitFor()
  await activate(saved.locator('.row-more'))
  const control = button(saved, '置顶')
  await control.waitFor()
  const times = await page.evaluate(() => window.listProgress)
  check(
    'W08-003',
    times.loading > 0 &&
      times.loading < times.revealed &&
      snapshot.targetId === target.id &&
      snapshot.revision === 0,
    '首屏目录行出现前按在线设备标注正在加载，未提前展示默认顺序',
  )
  check(
    'W09-096.pending',
    result.ok() &&
      result.url() === url &&
      snapshot.writable &&
      snapshot.targetId === target.id &&
      !!snapshot.scope &&
      !!snapshot.epoch &&
      (await live.isVisible()) &&
      (await control.isDisabled()) &&
      !(await notice.count()) &&
      writes.length === 1,
    '真实 H073 回包尚未交给工作台时目录仍显示，未允许改动偏好',
  )
  await notice.waitFor()
  const elapsed = performance.now() - started
  check(
    'W09-100',
    elapsed > 4400 &&
      elapsed < 7500 &&
      (await saved.isVisible()) &&
      (await live.isVisible()) &&
      (await control.isDisabled()) &&
      writes.length === 1,
    '延迟真实 H073 回包至前端五秒超时，按设备提示，目录仍可查看，不能覆盖偏好',
  )
  await first.release()
  const count = page.locator('.thread-entry')
  check(
    'W09-100.closed',
    (await count.count()) === 2 && (await control.isDisabled()) && (await notice.isVisible()),
    '超时后迟到结果未解除只读或移除目录',
  )
  const second = await hold(page, url, 'GET')
  let reads = 0
  page.on('request', (r) => {
    if (r.url() === url && r.method() === 'GET') reads++
  })
  await page.reload()
  const pending = await second.paused
  const real = await pending.json()
  await saved.waitFor()
  await activate(saved.locator('.row-more'))
  await control.waitFor()
  if (!(await control.isDisabled())) throw Error()
  if (!narrow) await activate(button(page, '搜索会话'))
  const lookup = page.getByRole('textbox', { name: '搜索会话', exact: true })
  const refresh = async (term) => {
    const requested = page.waitForResponse(
      (r) =>
        r.url().startsWith(url.replace('/preferences', '/threads?')) &&
        new URL(r.url()).searchParams.get('search') === term,
    )
    await lookup.fill(term)
    await lookup.press('Enter')
    const response = await requested
    const query = await response.json()
    await saved.waitFor()
    return response.ok() && query.targetId === target.id && query.epoch === snapshot.epoch
  }
  check(
    'W09-097.loading',
    (await refresh('alpha')) && reads === 1 && writes.length === 1,
    '目录查询改变、同一目标未完成的 H073 被复用',
  )
  if (!(await control.count())) await activate(saved.locator('.row-more'))
  const received = watch(page, url, 'GET')
  await second.release()
  const reply = await received
  await saved.locator('.quick-pin:enabled').waitFor()
  check(
    'W09-096.late',
    pending.ok() &&
      same(real, snapshot) &&
      same(await reply.json(), snapshot) &&
      (await reply.request().headerValue('x-rc-device')) === deviceId &&
      reads === 1 &&
      !(await notice.count()) &&
      writes.length === 1,
    '重载后目录先显示，同设备同代次的 H073 在超时前迟到后解锁，回包与实际读取一致',
  )
  check(
    'W09-097.ready',
    (await refresh('')) && reads === 1 && writes.length === 1,
    '偏好读取完成后清空搜索再次刷新，同修订免重复读取',
  )
}

async function device(run) {
  let allow
  await fixture(
    narrow,
    async (page, writes, activate) => {
      const initial = page.waitForResponse(api + 'targets')
      const pref = page.waitForResponse((r) => prefs.test(r.url()))
      const settings = page.waitForResponse(appearance)
      await page.goto(origin)
      const { deviceId } = await login(page, 'admin', password, activate)
      const t = (await (await initial).json()).items[0]
      const target = t.id,
        url = api + 'targets/' + encodeURIComponent(target) + '/preferences'
      const data = await (await pref).json(),
        config = await (await settings).json()
      const { live, saved } = rows(page)
      await saved.waitFor()
      const old = await saved.getAttribute('data-thread-id'),
        current = await live.getAttribute('data-thread-id')
      const ids = [old, current]
      const count = (endpoint) => writes.filter((v) => v === endpoint).length
      allow = (req) => {
        if (req.headers()['x-rc-device'] !== deviceId) return false
        if (req.method() === 'PATCH' && req.url() === url) {
          const body = req.postDataJSON()
          return (
            body.connectionEpoch === data.epoch &&
            body.scope === data.scope &&
            body.revision === 0 &&
            body.data.pins.length === 1 &&
            ids.includes(body.data.pins[0]) &&
            !body.data.manualOrder.length &&
            !Object.keys(body.data.seen).length
          )
        }
        if (req.method() === 'PUT' && req.url() === appearance) {
          const body = req.postDataJSON()
          return (
            Number.isSafeInteger(body.revision) &&
            body.settings.mutedSessions.every((x) => x.target === target && ids.includes(x.threadId))
          )
        }
        return false
      }
      const change = async (entry, label) => {
        await activate(entry.locator('.row-more'))
        await activate(button(entry, label))
      }
      await run({
        deviceId,
        target,
        url,
        data,
        config,
        live,
        saved,
        old,
        current,
        count,
        change,
        page,
        activate,
      })
      check(
        'FE4.races.writes',
        writes.length === 1 + count(appearance) + count(url),
        '限登录与目标范围内的偏好写入',
      )
    },
    (req) => !!allow && allow(req),
  )
}

async function conflict(first, other) {
  const { page, target, url, data, old, current, saved, live, count } = first
  check(
    'FE4.races.devices',
    first.deviceId !== other.deviceId &&
      same(data, other.data) &&
      data.revision === 0 &&
      data.writable &&
      !!data.scope &&
      !!data.epoch &&
      data.targetId === target &&
      old !== current &&
      old === other.old &&
      current === other.current &&
      first.config.revision === 0 &&
      same(first.config, other.config),
    '临时账号两个独立登录设备核对同目标、账户范围、偏好及设置修订',
  )
  const pending = await hold(page, url, 'PATCH')
  const failed = watch(page, url, 'PATCH')
  await first.change(saved, '置顶')
  const stale = (await pending.paused).postDataJSON()
  const winner = watch(other.page, url, 'PATCH')
  await other.change(other.live, '置顶')
  const committed = await winner
  const result = await committed.json()
  await pin(other.live).waitFor()
  const fresh = watch(page, url, 'GET')
  await pending.release()
  const rejected = await failed
  const reloaded = await fresh
  await page.getByText('alpha · 其他设备已更新偏好，已刷新，请重新应用本次修改。', { exact: true }).waitFor()
  await pin(live).waitFor()
  check(
    'W09-102.pin',
    committed.ok() &&
      result.revision === 1 &&
      same(result.data.pins, [current]) &&
      same(stale.data.pins, [old]) &&
      rejected.status() === 409 &&
      reloaded.ok() &&
      same(await reloaded.json(), result) &&
      !(await pin(saved).count()) &&
      (await pin(live).isVisible()) &&
      count(url) === 1 &&
      other.count(url) === 1,
    '两个设备按同一版分别置顶不同原始编号，后到 H074 获 409，H073 重新读取并显示已确认的另一行及冲突提示',
  )
  if (!rust) await protect(first, other)
  const paused = await hold(page, appearance, 'PUT')
  const put = watch(page, appearance, 'PUT')
  const want = rust ? '勿扰' : '取消勿扰'
  await first.change(saved, want)
  const outdated = (await paused.paused).postDataJSON()
  const peer = watch(other.page, appearance, 'PUT')
  await other.change(other.live, want)
  const concurrent = await peer
  const read = watch(page, appearance, 'GET')
  await paused.release()
  const res = await put
  const recovered = await (await read).json()
  const feedback = rust ? '个人设置未确认保存，请重新打开设置核对。' : '其他设备已修改设置，请重新打开设置。'
  const alert = page.locator('.thread-list').getByRole('alert').filter({ hasText: feedback })
  const toast = page.locator('.toast').filter({ hasText: feedback })
  await toast.waitFor()
  const start = performance.now()
  await alert.waitFor()
  check(
    'W09-095.feedback',
    rust
      ? concurrent.status() === 422 &&
          res.status() === 422 &&
          same(recovered, first.config) &&
          !(await bell(saved).count()) &&
          !(await bell(live).count()) &&
          same(outdated.settings.mutedSessions, [{ target, threadId: old }])
      : concurrent.ok() &&
          res.status() === 409 &&
          recovered.revision === 3 &&
          same(recovered, await concurrent.json()) &&
          (await bell(saved).isVisible()) &&
          !(await bell(live).count()) &&
          same(outdated.settings.mutedSessions, [{ target, threadId: current }]),
    rust
      ? '两个设备 H016 均被 422 拒绝，按旧修订回读，列表警告和短提示均可见，未虚构勿扰标记'
      : '同版 H016 仅先到请求确认，后到 409 保留另一端已确认结果，列表警告与短提示均可见',
  )
  await toast.waitFor({ state: 'detached' })
  const elapsed = performance.now() - start
  check(
    'W09-095.expiry',
    elapsed > 1700 &&
      elapsed < 5000 &&
      (await alert.isVisible()) &&
      count(appearance) === (rust ? 1 : 2) &&
      other.count(appearance) === (rust ? 1 : 2),
    '短提示约 2.4 秒后清除，列表仍提示设置未确认，两端无自动重放',
  )
  check(
    'W09-101.conflict',
    count(url) === 1 &&
      other.count(url) === 1 &&
      (await pin(live).isVisible()) &&
      !(await pin(saved).count()),
    '后续处理设置冲突时，前一次偏好冲突未被自动重放，保留另一端已确认的置顶',
  )
}
async function protect(first, other) {
  const { page, target, saved, current, old, count } = first
  const delayed = await hold(page, appearance, 'GET')
  const peer = watch(other.page, appearance, 'PUT')
  await other.change(other.live, '勿扰')
  const winner = await peer
  const incoming = await delayed.paused
  const remote = await incoming.json()
  const expected = [{ target, threadId: current }]
  const put = watch(page, appearance, 'PUT')
  await first.change(saved, '勿扰')
  await first.activate(first.live.locator('.row-more'))
  const busy = first.live.locator('.quick-mute:disabled')
  await busy.waitFor()
  check(
    'W09-094.pending',
    winner.ok() &&
      same(await winner.json(), remote) &&
      remote.revision === 1 &&
      same(remote.settings.mutedSessions, expected) &&
      count(appearance) === 0 &&
      !(await bell(saved).count()),
    '另一端确认勿扰触发当前设备读取，读取尚未结束时点击另一行未直接提交旧修订',
  )
  await first.activate(first.live.locator('.row-more'))
  await delayed.release()
  const submitted = await put
  const body = submitted.request().postDataJSON()
  const snapshot = await submitted.json()
  expected.push({ target, threadId: old })
  await bell(saved).waitFor()
  await bell(other.saved).waitFor()
  check(
    'W09-094.merged',
    submitted.ok() &&
      body.revision === 1 &&
      same(body.settings.mutedSessions, expected) &&
      snapshot.revision === 2 &&
      same(snapshot.settings.mutedSessions, expected) &&
      (await bell(first.live).isVisible()) &&
      (await bell(other.live).isVisible()) &&
      count(appearance) === 1 &&
      other.count(appearance) === 1,
    '按同一份最新快照与修订合并两个编号，两端铃铛均已同步，无覆盖',
  )
}
await pair(async () => {
  await fixture(narrow, delayed)
  await device((first) => device((other) => conflict(first, other)))
})
