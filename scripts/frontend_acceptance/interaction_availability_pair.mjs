// Observe H070 after real target versions. Simulate only visibility, an
// incomplete result, or a lookup refusal, as indicated by each variant.
import assert from 'node:assert/strict'
import { setTimeout as wait } from 'node:timers/promises'
import { api, narrow, button, pair, check } from './registry_fixture.mjs'
import { client, ids, one, stage, until, completeIndex } from './interaction_pair.mjs'

const variant = process.env.RC_TASK_SCENARIO
const status = { expired: 401, forbidden: 403, missing: 404 }[variant]
const denied = status === 403 || status === 404
const version = (p) => p.streams.at(-1)?.versions?.[p.target]?.revision
const intact = (p) =>
  !ids.size && !p.armed && !p.outgoing.length && !p.writes.some((u) => u.endsWith('/responses'))
const same = (p, index) =>
  index.targetId === p.target &&
  index.epoch === p.epoch &&
  index.complete &&
  one(index.items)?.threadId === p.thread &&
  one(one(index.items)?.pendingKeys) === p.first.key
async function marker(p, label) {
  const before = version(p)
  await stage(label)
  return until(() => version(p) > before && version(p))
}
// Page load can be idle before login. Observe a fresh live-read interval
// without catalog activity, including requests started before this step.
async function pendingQuiet(page, call) {
  const pending = new Set()
  const relevant = (r) => r.method() === 'GET' && [api + 'targets', call].includes(r.url())
  let last = performance.now()
  function started(r) {
    if (relevant(r) && !r.existingResponse() && !r.failure()) pending.add(r)
  }
  function settled(r) {
    if (relevant(r)) last = performance.now()
    pending.delete(r)
  }
  page.on('request', started).on('requestfinished', settled).on('requestfailed', settled)
  try {
    for (const req of await page.requests()) started(req)
    await until(() => !pending.size && performance.now() - last >= 900)
  } finally {
    page.off('request', started).off('requestfinished', settled).off('requestfailed', settled)
  }
}
async function run(p) {
  const { page, dock, dot, row } = p
  // Let the initial WSS snapshot's scheduled catalog refresh drain before
  // reserving the first H070 response for the explicit version change.
  if (denied) await page.waitForLoadState('networkidle')
  const call = p.base + '/pending'
  await pendingQuiet(page, call)
  const prior = await completeIndex(p, (i) => same(p, i))
  const session = api + 'auth/session'
  const deny = button(dock, '拒绝')
  await until(() => deny.isEnabled())
  const release = Promise.withResolvers()
  const reads = [],
    seen = []
  let baseline = Infinity
  let attempts = 0
  let block = status === 401,
    firstError,
    earlyCatalog = false,
    catalog = false
  page.on('response', (r) => {
    if ([401, 403, 404].includes(r.status())) firstError ??= r
    if (r.ok() && r.url() === p.base + '/active-threads') catalog = true
  })
  await page.route('**/*', async (route) => {
    const req = route.request()
    // A full refresh (including the 10 s poll) always starts at GET /targets.
    if (!reads.length && req.method() === 'GET' && req.url() === api + 'targets') earlyCatalog = true
    if (block && req.method() === 'GET' && req.url() !== session && req.url() !== call) {
      seen.push(req)
      await release.promise
    }
    await route.fallback()
  })
  await page.route(call, async (route) => {
    const req = route.request()
    if (req.method() !== 'GET' || req.headers()['x-rc-device'] !== p.device) return route.abort()
    // A catalog request may already be in flight when the version is advanced.
    // Never consume or rewrite it as the triggered read. Still count every
    // attempt for the hidden-page check.
    attempts++
    const note = { revision: version(p), request: req }
    if (!reads.length && !(note.revision > baseline)) return route.fallback()
    reads.push(note)
    if (status === 401 || variant === 'hidden' || reads.length !== 1) {
      if (variant === 'partial' && block) await release.promise
      return route.fallback()
    }
    const real = await route.fetch({ maxRedirects: 0, maxRetries: 0 })
    const data = await real.json()
    note.valid = real.ok() && same(p, data) && data.revision > prior.revision
    block = true
    if (denied) await route.fulfill({ status, json: { detail: 'fixture pending access denied' } })
    else await route.fulfill({ json: { ...data, complete: false, items: [] } })
  })
  async function advance() {
    if (status === 401) await page.context().clearCookies({ name: '__Host-rc-login-' + new URL(api).port })
    if (variant === 'hidden')
      await page.evaluate(() => {
        Object.defineProperty(document, 'visibilityState', { configurable: true, value: 'hidden' })
        document.dispatchEvent(new Event('visibilitychange'))
      })
    baseline = version(p)
    const changed = await marker(p, 'advance')
    if (variant === 'hidden') {
      await wait(1100)
      assert.ok(!attempts && !reads.length)
      await page.evaluate(() => {
        delete document.visibilityState
        document.dispatchEvent(new Event('visibilitychange'))
      })
    }
    return changed
  }
  try {
    // The page can close before the stream advances. A response timeout
    // must reach the fixture even when its version marker is still waiting.
    const [result, auth, changed] = await Promise.all([
      page.waitForResponse((r) => r.request() === reads[0]?.request),
      status === 401 ? page.waitForResponse(session) : null,
      advance(),
    ])
    if (denied) assert.ok(!earlyCatalog, 'Catalog refresh preceded the expected live pending read')
    assert.ok(reads[0].revision >= changed && result.status() === (status || 200))
    if (status === 401) {
      await page.getByRole('heading', { name: '登录工作台' }).waitFor()
      check(
        'W18-816',
        result === firstError &&
          auth.ok() &&
          (await auth.json()).authenticated === false &&
          !(await dock.count()) &&
          !(await page.locator('.workspace').count()) &&
          intact(p),
        '单临时设备清除合成登录 Cookie 后，WSS 版本上升触发的真实 H070 首先 401，H027 确认匿名，工作台和卡片撤下。未测多目标',
      )
      await stage('withdraw')
      return
    }
    if (denied) {
      await row.waitFor({ state: 'detached' })
      await dock.waitFor({ state: 'detached' })
      await until(() =>
        seen.some((r) => r.url() === api + 'targets' || r.url() === p.base + '/active-threads'),
      )
      check(
        status === 403 ? 'W18-817' : 'W18-818',
        result === firstError &&
          reads[0].valid &&
          intact(p) &&
          (await page.locator('.workspace').isVisible()),
        '当前连接 WSS 修订前进后的真实索引临交付改为 ' +
          status +
          '，移除该目标行与浮窗，保留登录工作台并安排重新核对。仅一目标',
      )
    } else if (variant === 'partial') {
      await until(() => deny.isDisabled())
      check(
        'W18-823',
        reads[0].valid && (await dot.isVisible()) && (await dock.isVisible()) && intact(p),
        '受控将已核实同代次的新索引标为不完整并移除条目，上次完整摘要与原卡仍在，按钮不可用',
      )
    } else {
      const idx = await completeIndex(p, (i) => same(p, i) && i.revision >= changed)
      check(
        'W18-812',
        same(p, await result.json()) && idx.revision > prior.revision && intact(p),
        '仅模拟页面隐藏与恢复，隐藏时版本前进逾一秒零拉取，前台按原设备读当前索引。仅一目标',
      )
    }
    // An outstanding read can cover 'again' without a duplicate (W18-811).
    // Isolate the next change by one quiet live-read interval.
    if (variant === 'hidden') await pendingQuiet(page, call)
    const before = reads.length
    const more = await marker(p, 'again')
    if (denied) {
      await wait(1200)
      check(
        'W18-825',
        !(await dock.count()) && !(await row.count()) && intact(p),
        '受控拒绝后暂缓完整目录，另一原生版本已到，目标旧待办与浮窗仍撤下。未验草稿、响应锁或授权序号',
      )
    }
    block = false
    release.resolve()
    const fresh = await completeIndex(p, (i) => same(p, i) && i.revision >= more)
    await dot.waitFor({ state: 'attached' })
    await until(() => deny.isEnabled())
    if (denied) {
      await until(() => catalog)
      check(
        'W18-824',
        fresh.revision >= more && reads.length > before && intact(p),
        '放行完整目录，已见真实已加载会话 GET 与达到当前修订的完整索引，恢复原待办。拒绝由受控响应触发',
      )
    } else if (variant === 'hidden')
      check(
        'W18-811',
        reads.slice(before).some((r) => r.revision >= more) && intact(p),
        '可见时合成目标版本再次递增，按相同设备与代次读取目标新索引。未验跨目标并发或全局节流',
      )
    const seenAt = version(p)
    await stage('withdraw')
    const end = await completeIndex(p, (i) => !i.items.length && i.revision > seenAt)
    await dock.waitFor({ state: 'detached' })
    await dot.waitFor({ state: 'detached' })
    if (variant === 'hidden')
      check(
        'W18-820',
        end.revision >= version(p) && intact(p),
        '先核实当前修订完整索引仍含原键，合成端主动退场后实读空索引，红点和原待办同时撤下。未测乱序旧页',
      )
  } finally {
    block = false
    release.resolve()
  }
}
await pair(() => client(narrow, run))
