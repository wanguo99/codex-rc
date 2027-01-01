// Current W09 deadlines. Keep the historical five-second probe separate.
import assert from 'node:assert/strict'
import { isDeepStrictEqual as same } from 'node:util'
import { api, button, check, fixture, login, narrow, origin, pair, password } from './registry_fixture.mjs'

// Keep the original Response and the application's own signal. Only delay
// delivery, first beyond five seconds, then on reload past both deadlines.
function delayReads(twice) {
  const send = window.fetch.bind(window)
  const state = (window.preferenceTimes = { reads: [], notice: 0 })
  const gate = Promise.withResolvers()
  window.releasePreference = gate.resolve
  new MutationObserver(() => {
    if (
      !state.notice &&
      [...document.querySelectorAll('.thread-list [role="status"]')].some(
        (node) => node.textContent.trim() === 'alpha · 会话偏好读取超时' && node.getClientRects().length,
      )
    )
      state.notice = performance.now()
  }).observe(document, { subtree: true, childList: true, characterData: true })
  window.fetch = async (url, options) => {
    const path = new URL(url, location.href)
    if (
      path.origin !== location.origin ||
      options?.method !== 'GET' ||
      !/^\/api\/v2\/targets\/[^/]+\/preferences$/.test(path.pathname)
    )
      return send(url, options)
    const read = { start: performance.now() }
    state.reads.push(read)
    if (state.reads.length > (twice ? 2 : 1)) return send(url, options)
    const deadline = Promise.withResolvers()
    options.signal.addEventListener(
      'abort',
      () => {
        read.abort = performance.now()
        deadline.resolve()
      },
      { once: true },
    )
    const response = await send(url, options)
    await response.clone().arrayBuffer()
    read.buffered = performance.now()
    if (twice) {
      await deadline.promise
      await new Promise((resolve) => setTimeout(resolve, 75))
    } else await gate.promise
    read.delivered = performance.now()
    return response
  }
}

async function run(page, writes, activate) {
  const replies = [],
    versions = []
  page.on('response', (r) => {
    if (r.url().endsWith('/preferences')) replies.push(r)
  })
  page.on('websocket', (ws) =>
    ws.on('framereceived', ({ payload }) => {
      const event = JSON.parse(payload)
      if (event.type === 'targets.changed') versions.push(event.targets)
    }),
  )
  await page.goto(origin)
  await page.evaluate(delayReads, false)
  const [targets, { deviceId }] = await Promise.all([
    page.waitForResponse(api + 'targets'),
    login(page, 'admin', password, activate),
  ])
  const [target] = (await targets.json()).items
  const base = api + 'targets/' + encodeURIComponent(target.id)
  const entry = (name) =>
    page.locator('.thread-entry').filter({ has: page.getByText('alpha ' + name, { exact: true }) })
  const saved = entry('history'),
    live = entry('current')
  const notice = page.getByText('alpha · 会话偏好读取超时', { exact: true })
  const control = button(saved, '置顶')
  const times = () => page.evaluate(() => window.preferenceTimes)
  const search = page.getByRole('textbox', { name: '搜索会话', exact: true })
  async function refresh(term) {
    if (!(await search.isVisible())) await activate(button(page, '搜索会话'))
    const matches = (r) =>
      r.url().startsWith(base + '/threads?') && new URL(r.url()).searchParams.get('search') === term
    const [response] = await Promise.all([
      page.waitForResponse(matches),
      search.fill(term).then(() => search.press('Enter')),
    ])
    const data = await response.json()
    assert.ok(response.ok() && data.targetId === target.id && data.epoch === first.epoch)
    await saved.waitFor()
  }
  const readOnly = async () => {
    await saved.waitFor()
    if (!(await control.isVisible())) await activate(saved.locator('.row-more'))
    return (await live.isVisible()) && (await control.isVisible()) && (await control.isDisabled())
  }
  const quiet = () => writes.length === 1 && writes[0] === api + 'auth/login'
  await page.waitForFunction(() => window.preferenceTimes.reads[0]?.buffered)
  const first = await replies[0].json()
  const scoped = async (index) => {
    const r = replies[index]
    const markers = versions.map((v) => v[target.id]).filter(Boolean)
    return (
      r?.ok() &&
      !r.headers()['x-rc-stub'] &&
      r.url() === base + '/preferences' &&
      r.request().method() === 'GET' &&
      r.request().headers()['x-rc-device'] === deviceId &&
      first.targetId === target.id &&
      first.epoch &&
      first.scope &&
      first.writable &&
      first.revision === 0 &&
      same(await r.json(), first) &&
      markers.length &&
      markers.every((v) => v.epoch === first.epoch && v.preferencesRevision === 0)
    )
  }
  check(
    'W09-096.pending',
    (await readOnly()) && (await scoped(0)) && quiet(),
    '真实 H073 已成功但未交付，两行可见，置顶禁用，除登录外无写入',
  )
  await refresh('alpha')
  check('W09-097.loading', (await times()).reads.length === 1 && quiet(), '目录搜索改变，复用同一在途读取')
  await page.waitForFunction(() => performance.now() - window.preferenceTimes.reads[0].start > 5500)
  const pending = await times()
  check(
    'W09-096.grace',
    !pending.notice && !pending.reads[0].abort && replies.length === 1 && (await readOnly()) && quiet(),
    '超过旧五秒仍无超时或重复读取，当前设备保持只读',
  )
  await page.evaluate(() => window.releasePreference())
  await saved.locator('.quick-pin:enabled').waitFor()
  const [late] = (await times()).reads
  check(
    'W09-096.late',
    late.delivered - late.start > 5000 &&
      late.delivered - late.start < 15000 &&
      !late.abort &&
      !(await notice.count()) &&
      replies.length === 1 &&
      quiet(),
    '同设备同代次成功回包在十五秒前交付，真实置顶按钮解锁，无补读或保存',
  )

  await refresh('')
  check('W09-097.ready', (await times()).reads.length === 1 && quiet(), '同修订再次刷新目录，无重复读取')
  versions.length = 0
  await page.addInitScript(delayReads, true)
  await page.reload()
  await page.waitForFunction(() => window.preferenceTimes.reads[1]?.buffered, null, { timeout: 23000 })
  const retrying = await times()
  const [one, two] = retrying.reads
  const expired = (r) =>
    r.buffered < r.abort && r.abort - r.start >= 14500 && r.abort - r.start < 19000 && r.delivered > r.abort
  check(
    'W09-097.retry',
    expired(one) &&
      two.start - one.delivered >= 1950 &&
      two.start - one.delivered < 4500 &&
      !retrying.notice &&
      replies.length === 3 &&
      (await scoped(1)) &&
      (await scoped(2)) &&
      (await readOnly()) &&
      quiet(),
    '重载后首读十五秒取消，成功内容迟到不解锁。同一偏好修订两秒后仅补读一次，不提前提示',
  )
  await notice.waitFor({ timeout: 20000 })
  // The deadline can be reported before fetch gives the late data back.
  // Check both its onset and whether it survives delivery and a render.
  await page.waitForFunction(() => window.preferenceTimes.reads[1]?.delivered)
  await page.evaluate(() => new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(done))))
  const failed = await times()
  const second = failed.reads[1]
  check(
    'W09-100.second',
    expired(second) &&
      failed.notice >= second.abort &&
      (await notice.isVisible()) &&
      replies.length === 3 &&
      (await readOnly()) &&
      quiet(),
    '第二次十五秒超时才按目标提示，迟到成功未清警告或解锁，历史与当前行仍可见',
  )

  await page.waitForFunction(
    () => performance.now() - window.preferenceTimes.reads[1].delivered >= 28000,
    null,
    { timeout: 33000 },
  )
  await refresh('alpha')
  check(
    'W09-097.cooldown',
    (await times()).reads.length === 2 &&
      replies.length === 3 &&
      (await notice.isVisible()) &&
      (await readOnly()) &&
      quiet(),
    '第二次超时后二十八秒刷新同修订目录仍无第三次偏好读取',
  )
  await page.waitForFunction(() => performance.now() - window.preferenceTimes.reads[1].delivered >= 30250)
  await refresh('')
  if (!(await control.isVisible())) await activate(saved.locator('.row-more'))
  await saved.locator('.quick-pin:enabled').waitFor()
  const recovered = await times()
  check(
    'W09-097.resumed',
    recovered.reads.length === 3 &&
      recovered.reads[2].start - second.delivered >= 29950 &&
      recovered.reads[2].start - second.delivered < 33000 &&
      replies.length === 4 &&
      (await scoped(3)) &&
      !(await notice.count()) &&
      quiet(),
    '同修订冷却三十秒后真实 H073 重新读取，原作用域恢复可编辑，提示消失，全程无偏好写入',
  )
}
await pair(() => fixture(narrow, run))
