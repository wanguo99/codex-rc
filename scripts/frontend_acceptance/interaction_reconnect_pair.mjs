import assert from 'node:assert/strict'
import { setTimeout as wait } from 'node:timers/promises'
import { api, button, check, menu, narrow, pair } from './registry_fixture.mjs'
import { client, ids, one, stage, completeIndex, latest, until } from './interaction_pair.mjs'
import { switchInline } from './interaction_approvals_pair.mjs'

const variant = process.env.RC_TASK_SCENARIO
const inside = variant === 'inline'
const note = ' Unsaved synthetic note '
const quiet = (p) =>
  !ids.size && !p.outgoing.length && !p.armed && !p.writes.some((url) => url.endsWith('/responses'))
const scope = (p, key, i) =>
  i.targetId === p.target &&
  i.epoch === p.epoch &&
  i.complete &&
  one(i.items)?.threadId === p.thread &&
  one(one(i.items).pendingKeys) === key
const version = (p) => p.streams.at(-1)?.versions?.[p.target]?.revision

async function prepare(p) {
  if (inside) await switchInline(p)
  const panel = inside ? p.page.locator('.reader-inline-interaction') : p.dock
  await stage('retire')
  await completeIndex(p, (i) => !i.items.length)
  await panel.waitFor({ state: 'detached' })
  // Disconnecting invalidates the index. W18-660 then falls back to
  // the committed thread snapshot, which may still cover the interval
  // between retiring the approval and publishing the replacement.
  const catalogs = new Map()
  const capture = (response) => {
    if (!response.ok() || response.request().method() !== 'GET') return
    if (response.url() === p.base + '/active-threads') catalogs.set('active', response)
    if (response.url().startsWith(p.base + '/threads?')) catalogs.set('page', response)
  }
  p.page.on('response', capture)
  await stage('note')
  const current = one((await latest(p, (q) => one(q.questions)?.question === 'Reconnect draft?')).pending)
  await completeIndex(p, (i) => scope(p, current.key, i))
  await until(async () => {
    if (catalogs.size !== 2) return false
    for (const response of catalogs.values()) {
      const data = await response.json().catch(() => null)
      if (data?.targetId !== p.target || data?.epoch !== p.epoch) return false
      const row = data.threads.find((r) => r.id === p.thread)
      if (!row?.needsAttention || one(row.pendingKeys) !== current.key) return false
    }
    return true
  })
  p.page.off('response', capture)
  if (!inside) await p.activate(panel.locator('.interaction-banner-main'))
  const edit = panel.locator('.question input')
  await edit.fill(note)
  const submit = button(panel, '提交答案')
  await until(() => submit.isEnabled())
  return { edit, submit, current }
}
async function leave(p, { current }) {
  const { page, activate } = p
  const url = p.base + '/pending'
  if (narrow) await activate(button(page, '展开导航侧栏'))
  await activate(menu(page))
  const logout = page.getByRole('menuitem', { name: '退出登录', exact: true })
  await logout.waitFor()
  let count = 0,
    real = false
  const before = version(p)
  await page.route(url, async (route) => {
    const req = route.request()
    if (req.method() !== 'GET' || req.headers()['x-rc-device'] !== p.device) return route.abort()
    if (count++) return route.fallback()
    const actual = await route.fetch({ maxRetries: 0, maxRedirects: 0 })
    const body = await actual.json()
    real = actual.ok() && scope(p, current.key, body) && body.revision > before
    await route.fulfill({
      status: 429,
      headers: { 'Retry-After': '3' },
      json: { detail: 'Synthetic bounded delay.' },
    })
  })
  const declined = page.waitForResponse((r) => r.url() === url && r.status() === 429)
  await stage('advance')
  await declined
  const start = Date.now()
  const result = page.waitForResponse(api + 'auth/logout')
  await activate(logout)
  assert.ok((await result).ok())
  await button(page, '登录').waitFor()
  const elapsed = Date.now() - start
  await wait(3750)
  check(
    'W18-810',
    real && count === 1 && elapsed < 3000 && !(await page.locator('.workspace').count()) && quiet(p),
    '真实同代次索引首次受控返回 429 和三秒等待，真实注销已先完成。再经过等待期未重试旧身份的 H070，未提交原请求',
  )
}
async function readRace(p, { edit, submit, current }) {
  const { page } = p
  const before = p.streams.at(-1)
  const path = p.path + '/interactions',
    index = p.base + '/pending'
  const old = variant === 'older'
  await page.evaluate(
    ({ first, index, old }) => {
      const native = window.fetch
      const release = Promise.withResolvers(),
        next = Promise.withResolvers()
      const observed = (window.scopeReads = { deliver: release.resolve, permit: next.resolve, ids: [] })
      window.fetch = async function (input, options) {
        const url = new URL(input, location.href).href
        if (options?.method !== 'GET' || ![first, index].includes(url))
          return Reflect.apply(native, this, arguments)
        const isInitial = !observed.old && url === first
        const phase = observed.closing
        if (isInitial) observed.old = { signal: options.signal }
        const response = await Reflect.apply(native, this, arguments)
        if (!response.ok) return response
        const body = await response.clone().json()
        if (isInitial) {
          observed.old.data = body
          await release.promise
          observed.old.presented = true
          if (old)
            return new Response('{"detail":"synthetic stale error"}', {
              status: 422,
              headers: { 'Content-Type': 'application/json' },
            })
          return new Response(JSON.stringify(body), { headers: { 'Content-Type': 'application/json' } })
        }
        if (phase && url === index) {
          observed.fresh = body
          await next.promise
          observed.ready = true
        }
        return response
      }
    },
    { first: old ? index : path, index, old },
  )
  const seen = new Set()
  const reads = [
    path,
    p.path + '/control',
    p.base + '/operations?' + new URLSearchParams({ threadId: p.thread }),
    api + 'targets',
  ]
  if (old) await stage('advance')
  await page.waitForFunction(() => window.scopeReads.old?.data)
  const previous = await page.evaluate(() => window.scopeReads.old.data)
  assert.ok(
    old
      ? scope(p, current.key, previous)
      : previous.targetId === p.target &&
          previous.epoch === p.epoch &&
          one(previous.pending)?.key === current.key,
  )
  try {
    await page.evaluate(() => {
      window.scopeReads.closing = true
      window.closePairStream()
    })
    await until(
      () =>
        before.closed &&
        p.streams.at(-1) !== before &&
        p.streams.at(-1)?.versions?.[p.target]?.epoch === p.epoch,
    )
    await page.waitForFunction(() => window.scopeReads.fresh && window.scopeReads.old.signal.aborted)
    const real = await page.evaluate(() => window.scopeReads.fresh)
    assert.ok(scope(p, current.key, real))
    const blocked =
      (await submit.isDisabled()) &&
      (await edit.inputValue()) === note &&
      (await p.dot.count()) === 1 &&
      quiet(p)
    if (inside)
      check(
        'W18-703',
        blocked,
        '会话内 H091 已实读尚未交付。关闭临时客户端 WSS 后旧信号中止，恢复的 H070 暂缓交付，原稿仍在但不能发送',
      )
    else if (!old)
      check(
        'W18-830',
        blocked,
        '工作台同目标 WSS 重连，真实新 H070 尚未交付时保留待办与草稿但禁止提交。未检查内部 complete 字段',
      )
    else assert.ok(blocked)
    const detailCount = p.details.length
    page.on('response', (r) => {
      if (
        r.ok() &&
        r.request().method() === 'GET' &&
        r.request().headers()['x-rc-device'] === p.device &&
        reads.includes(r.url())
      )
        seen.add(r.url())
    })
    const start = Date.now()
    await page.evaluate(() => window.scopeReads.permit())
    await page.waitForFunction(() => window.scopeReads.ready)
    await until(() => p.details.length > detailCount && seen.size === 4)
    await (old ? reopenVerified(p, edit, submit) : until(() => submit.isEnabled()))
    const elapsed = Date.now() - start
    const updated = one((await latest(p)).pending)
    await page.evaluate(() => window.scopeReads.deliver())
    await page.waitForFunction(() => window.scopeReads.old.presented)
    await wait(300)
    const safe =
      updated.key === current.key &&
      updated.contextVersion === current.contextVersion &&
      (await edit.inputValue()) === note &&
      (await submit.isEnabled()) &&
      (await p.dot.count()) === 1 &&
      !p.streams.at(-1).closed &&
      quiet(p)
    if (inside)
      check(
        'W18-705',
        safe,
        '恢复真实 H070 后 H091、H086、H067 与 H045 重读同题同版本，草稿保留；已失效详情再到不改变当前题',
      )
    else if (old)
      check(
        'W18-800',
        safe && real.revision >= previous.revision && !(await page.getByText(/待处理列表未更新/).count()),
        '旧 H070 成功读回后暂缓交付，断线恢复已重新核验。如题面已折叠先重开并核实原稿，旧信号取消后受控迟交 422，不使当前题回退。仅覆盖跨恢复代数',
      )
    else
      check(
        'W18-656',
        safe && elapsed < 3000,
        '新 H070 到达后三秒内真实重读四项，浮窗同题未提交答案仍在。未覆盖排队项',
      )
  } finally {
    await page.evaluate(() => {
      window.scopeReads.permit()
      window.scopeReads.deliver()
    })
  }
}
async function run(p) {
  const state = await prepare(p)
  if (variant === 'logout') await leave(p, state)
  else await readRace(p, state)
  await stage('finish')
  if (variant !== 'logout') await completeIndex(p, (i) => !i.items.length)
  assert.ok(quiet(p))
}
await pair(() => client(narrow, run))

// Some engines recreate the collapsed banner during transport recovery.
// Verify the unsent draft before releasing the obsolete error. Never
// reopen the question (or retype its draft) after that delivery.
async function reopenVerified(p, edit, submit) {
  const banner = p.dock.locator('.interaction-banner-main')
  await until(async () => (await submit.count()) || (await banner.count()))
  if (await banner.count()) {
    assert.equal(await banner.getAttribute('aria-expanded'), 'false')
    assert.ok(await p.dock.getByText('Reconnect draft?', { exact: true }).isVisible())
    await p.activate(banner)
  }
  await until(() => submit.isEnabled())
  assert.equal(await edit.inputValue(), note)
}
