// Only the fixture's genuine, inconclusive message results enter the sequence.
// Controlled GET and review POST replies are changed after real service reads
// or commits. Each commit is looked up separately before the next message.
import assert from 'node:assert/strict'
import { narrow, button, field, fixture, pair, check, api } from './registry_fixture.mjs'
import {
  base,
  selected,
  epoch,
  firstText,
  permit,
  open,
  message,
  matches,
  journal,
} from './delivery_fixture.mjs'

const variant = process.env.RC_TASK_SCENARIO
const calls = new Set()
let send = false
function allow(req) {
  if (!permit(req)) return false
  if (req.method() !== 'POST') return true
  if (!send || req.url() !== selected + '/messages' || req.postDataJSON().text !== firstText) return false
  send = false
  return true
}

async function create(ctx) {
  const { input, activate, writes, page } = ctx
  await input.fill(firstText)
  await ctx.send.waitFor()
  const pending = page.waitForResponse(selected + '/messages')
  send = true
  await activate(ctx.send)
  const response = await pending
  const data = writes.at(-1)
  const id = data.operationId
  const same = (row, done = false) => matches(row, id, 'message', 'unknown') && row.reviewed === done
  assert.ok(
    response.ok() && !send && message(data, firstText, null) && same(await response.json()) && !calls.has(id),
  )
  calls.add(id)
  const menu = button(page, '核对上次操作')
  await menu.waitFor()
  const path = base + '/operations/' + id
  const badge = button(page, '发送结果待核对')
  const keep = () => journal(page, id)
  const panel = page.getByRole('dialog', { name: '会话操作记录', exact: true })
  const row = panel.locator('.operation-history-item').filter({ has: page.getByText(id, { exact: true }) })
  const mark = button(row, '已在原终端核对')
  const alert = panel.getByRole('alert')
  const refreshed = row.getByText('结果未知 · 已人工核对', { exact: true })
  async function enter() {
    await activate(menu)
    await mark.waitFor()
    assert.ok(await keep())
  }
  async function confirm() {
    page.once('dialog', async (d) => {
      if (d.type() === 'confirm' && d.message().includes('原终端') && d.message().includes('不会再次提交'))
        await d.accept()
      else await d.dismiss()
    })
    await activate(mark)
  }
  async function exact(trigger, override = null, event = 'click') {
    // An automatic receipt poll can use the same URL. For the review
    // action arm the transformation only after the real confirm returned.
    await page.evaluate(
      ({ path, override, review, event }) => {
        let active = false
        const native = window.fetch
        window.deliveredReceipt = false
        if (review) {
          const ask = window.confirm
          window.confirm = function (...args) {
            window.confirm = ask
            const yes = Reflect.apply(ask, this, args)
            active = yes
            return yes
          }
        } else {
          // Do not let a background read consume the override before
          // activation of the badge or submission of the exact ID.
          document.addEventListener(
            event,
            () => {
              active = true
            },
            { capture: true, once: true },
          )
        }
        window.fetch = async function (input, options) {
          if (!active || options?.method !== 'GET' || new URL(input, location.href).href !== path)
            return Reflect.apply(native, this, arguments)
          window.fetch = native
          const reply = await Reflect.apply(native, this, arguments)
          const data = await reply.clone().json()
          window.deliveredReceipt = reply.ok
          if (!override) return reply
          const fail = override === 'fail'
          return new Response(
            JSON.stringify(fail ? { detail: 'fixture read error' } : { ...data, ...override }),
            { status: fail ? 422 : 200, headers: { 'Content-Type': 'application/json' } },
          )
        }
      },
      { path, override, review: trigger === confirm, event },
    )
    const fresh = page.waitForResponse(path)
    await trigger()
    const reply = await fresh
    await page.waitForFunction(() => window.deliveredReceipt)
    assert.ok(reply.ok() && same(await reply.json()))
  }
  const stable = async () =>
    (await mark.isEnabled()) &&
    (await keep()) &&
    (await row.getByText('结果未知', { exact: true }).isVisible()) &&
    writes.length === calls.size
  return {
    ...ctx,
    id,
    same,
    path,
    menu,
    badge,
    keep,
    panel,
    row,
    mark,
    alert,
    refreshed,
    enter,
    confirm,
    exact,
    stable,
  }
}

async function history(ctx) {
  const { activate, page, panel, control, alert, badge, keep, exact, enter, id } = ctx
  await exact(() => activate(badge), 'fail')
  await page.getByText('fixture read error', { exact: true }).waitFor()
  check(
    'W17-141',
    (await keep()) && (await badge.isEnabled()) && ctx.writes.length === 1,
    '受控原编号查询失败，当前会话显示原因，保留问号和核对编号，未重发',
  )
  await enter()
  const refresh = button(panel, '刷新操作记录')
  const state = field(panel, '操作状态')
  const url = base + '/operation-history?' + new URLSearchParams({ threadId: control.thread.id })
  const empty = panel.getByText('暂无操作记录。', { exact: true })
  const gate = Promise.withResolvers()
  const begun = Promise.withResolvers()
  let stale
  await page.route(
    url,
    async (route) => {
      if (route.request().method() !== 'GET') return route.abort()
      const real = await route.fetch({ maxRedirects: 0, maxRetries: 0 })
      stale = real.ok() && (await real.json()).items.some((r) => ctx.same(r))
      begun.resolve()
      await gate.promise
      await route.fulfill({ response: real })
    },
    { times: 1 },
  )
  try {
    await activate(refresh)
    await begun.promise
    const current = page.waitForResponse(url + '&state=rejected')
    await state.selectOption('rejected')
    const answer = await current
    assert.ok(answer.ok() && !(await answer.json()).items.length)
    await empty.waitFor()
  } finally {
    gate.resolve()
  }
  await page.evaluate(
    () => new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve))),
  )
  check(
    'W21-026',
    stale &&
      (await empty.isVisible()) &&
      !(await alert.count()) &&
      (await refresh.isEnabled()) &&
      !(await ctx.row.count()) &&
      (await state.inputValue()) === 'rejected',
    '暂缓真实未筛选页，已拒绝筛选先返回空。旧页取消后没有覆盖新列表或显示错误',
  )
  let failed = false
  await page.route(
    url,
    async (route) => {
      if (route.request().method() !== 'GET') return route.abort()
      const original = await route.fetch({ maxRedirects: 0, maxRetries: 0 })
      failed = original.ok() && (await original.json()).items.some((r) => ctx.same(r))
      await route.fulfill({ status: 422, json: { detail: 'fixture list error' } })
    },
    { times: 1 },
  )
  await state.selectOption('')
  await alert.filter({ hasText: 'fixture list error' }).waitFor()
  await activate(refresh)
  await ctx.mark.waitFor()
  assert.ok(failed && !(await alert.count()))
  const input = field(panel, '操作 ID')
  await input.fill(id)
  await exact(() => input.press('Enter'), 'fail', 'keydown')
  await alert.filter({ hasText: 'fixture read error' }).waitFor()
  await activate(refresh)
  await ctx.mark.waitFor()
  check(
    'W21-027',
    !(await alert.count()) && (await ctx.stable()),
    '列表与原编号查询各在真实读取后受控报错，刷新后分别恢复记录并清除错误',
  )
}
async function intermediate(ctx, alter, notice) {
  const { exact, confirm, alert, stable } = ctx
  const before = ctx.reviews.length
  await exact(confirm, alter)
  await alert.filter({ hasText: notice }).waitFor()
  return (await stable()) && ctx.reviews.length === before
}

async function mismatch(ctx, entry, index) {
  const { activate, page, panel, alert, mark, refreshed, path, id, same, keep, confirm, exact, stable } = ctx
  if (!index) await history(ctx)
  else await ctx.enter()
  const [code, key, fieldValue, label] = entry
  const override = { [key]: fieldValue }
  const scope = '操作记录范围不匹配。'
  const wrong = '操作核对响应不匹配。'
  const hidden = key === 'redact'
  const lost = key === 'drop'
  let guarded = true
  if (index === 0) {
    const waiting = '操作仍在提交或等待确认。'
    check(
      'W21-066',
      await intermediate(ctx, { state: 'submitting' }, waiting),
      '受控按号复读显示提交中，原行仍未知，不允许人工覆盖',
    )
    check(
      'W21-067',
      await intermediate(ctx, { state: 'awaiting_confirmation' }, waiting),
      '受控按号复读显示等待确认，不写核对记录',
    )
  }
  if (index < 4) guarded = await intermediate(ctx, override, scope)
  if (hidden) {
    const lookup = field(panel, '操作 ID')
    await lookup.fill(id)
    await exact(() => lookup.press('Enter'), { threadId: null }, 'keydown')
    await mark.waitFor()
    assert.ok(!(await ctx.row.getByText(ctx.control.thread.id, { exact: true }).count()))
  }
  // A separate, successful background read can already settle the
  // operation. Hold such reads only between the real review request and
  // checking the immediate UI reaction. Never change their responses.
  let commitInFlight = false
  const release = Promise.withResolvers()
  const recent = base + '/operations?' + new URLSearchParams({ threadId: ctx.control.thread.id })
  const waitForReaction = async (route) => {
    if (route.request().method() === 'GET' && commitInFlight) await release.promise
    await route.fallback()
  }
  await page.route(path, waitForReaction)
  await page.route(recent, waitForReaction)
  let committed = false
  const url = path + '/review'
  await page.route(
    url,
    async (route) => {
      const req = route.request()
      if (req.method() !== 'POST' || JSON.stringify(req.postDataJSON()) !== '{}' || committed)
        return route.abort()
      commitInFlight = true
      const response = await route.fetch({ maxRedirects: 0, maxRetries: 0 })
      const result = await response.json()
      committed = response.ok() && same(result, true)
      if (!committed || lost) return route.abort('failed')
      await route.fulfill({ json: { ...result, ...(hidden ? { threadId: null } : override) } })
    },
    { times: 1 },
  )
  try {
    await exact(confirm, hidden ? { threadId: null } : null)
    if (hidden) {
      await refreshed.waitFor()
      check(
        code,
        committed &&
          !(await keep()) &&
          !(await mark.count()) &&
          !(await ctx.row.getByText(ctx.control.thread.id, { exact: true }).count()) &&
          ctx.reviews.length === index + 1,
        '精确查找、复核与真实核对回包仅受控隐去会话号。本页仅一个匹配的未决消息，解除原编号且不补显会话号，未测多来源冲突',
      )
    } else {
      const expected = lost
        ? '网络连接异常，请核对操作结果。'
        : key === 'action' || key === 'reviewed'
          ? wrong
          : scope
      await alert.filter({ hasText: expected }).waitFor()
      const rejected = committed && guarded && (await stable()) && ctx.reviews.length === index + 1
      const read = page.waitForResponse(path)
      release.resolve()
      if (index) {
        const lookup = field(panel, '操作 ID')
        await lookup.fill(id)
        await lookup.press('Enter')
      } else await activate(button(panel, '刷新操作记录'))
      const real = await read
      await refreshed.waitFor()
      check(
        code,
        rejected &&
          real.ok() &&
          same(await real.json(), true) &&
          !(await keep()) &&
          !(await alert.count()) &&
          ctx.reviews.length === index + 1,
        label + '，拒收后保留原未决状态。再次按号读取服务端实际已核对回执，仅核对写入一次',
      )
    }
  } finally {
    release.resolve()
    await page.unroute(path, waitForReaction)
    await page.unroute(recent, waitForReaction)
  }
  await activate(button(panel, '关闭操作记录'))
  await panel.waitFor({ state: 'detached' })
}

async function terminal(ctx) {
  const { page, activate, exact, badge, confirm, mark, row, keep, control } = ctx
  const accepted = variant.endsWith('confirmed')
  const state = accepted ? 'confirmed' : 'rejected'
  if (!variant.startsWith('badge')) {
    await ctx.enter()
    await exact(confirm, { state })
    await row.getByText(accepted ? '已确认' : '已拒绝', { exact: true }).waitFor()
    check(
      accepted ? 'W21-063' : 'W21-064',
      !(await mark.count()) && !(await keep()) && !ctx.reviews.length && ctx.writes.length === 1,
      '受控复查结果已' + (accepted ? '确认' : '拒绝') + '，直接采纳终态，无额外写入',
    )
  } else {
    const urls = [
      selected + '/control',
      base + '/operations?' + new URLSearchParams({ threadId: control.thread.id }),
      api + 'targets',
    ]
    const after = new Set()
    let read = false
    page.on('response', (r) => {
      if (r.url() === ctx.path) read = true
    })
    page.on('request', (r) => {
      if (read && urls.includes(r.url()) && r.method() === 'GET') after.add(r)
    })
    const checks = Promise.all(
      urls.map((url) => page.waitForResponse((r) => r.url() === url && r.ok() && after.has(r.request()))),
    )
    await exact(() => activate(badge), { state })
    const [controlNow, recent, targets] = await Promise.all((await checks).map((r) => r.json()))
    const correct =
      controlNow.epoch === epoch &&
      controlNow.thread.id === control.thread.id &&
      recent.items.some((r) => ctx.same(r)) &&
      targets.items.some((t) => t.id === control.targetId && t.manageable)
    const failed = button(page, '发送失败')
    await badge.waitFor({ state: 'detached' })
    if (!accepted) {
      await activate(failed)
      const retry = page.getByRole('dialog', { name: '重新发送消息？' })
      await button(retry, '重新发送').waitFor()
      await activate(button(retry, '取消'))
    }
    check(
      accepted ? 'W17-143' : 'W17-142',
      correct &&
        !(await keep()) &&
        !(await badge.count()) &&
        (await failed.count()) === Number(!accepted) &&
        ctx.writes.length === 1 &&
        !ctx.reviews.length,
      '问号复查受控返回已' +
        (accepted ? '确认，撤下问号' : '拒绝，可打开重发确认但主动取消') +
        '。三项控制复读保持真实，无重发',
    )
  }
}

async function run(page, _writes, activate) {
  const ctx = await open(page, activate)
  ctx.reviews = []
  page.on('request', (r) => {
    if (r.method() === 'POST' && r.url().endsWith('/review')) ctx.reviews.push(r)
  })
  if (variant !== 'fields') await terminal(await create(ctx))
  else {
    const list = [
      ['W21-068', 'targetId', 'another', '受控更换精确查询和已核对响应的目标'],
      ['W21-069', 'threadId', 'another', '受控更换精确查询和已核对响应的会话'],
      [
        'W21-070',
        'operationId',
        '11111111-2222-4333-8444-555555555555',
        '受控更换精确查询和已核对响应的编号',
      ],
      ['W21-071', 'action', 'interrupt', '受控更换精确查询和已核对响应的动作'],
      ['W21-072', 'reviewed', false, '受控撤销已核对响应的核对标记'],
      ['W21-062', 'drop', true, '真实核对提交后仅丢弃浏览器回包'],
      ['W21-073', 'redact'],
    ]
    for (const [i, entry] of list.entries()) await mismatch(await create(ctx), entry, i)
    assert.ok(
      ctx.reviews.length === list.length && calls.size === list.length && ctx.writes.length === list.length,
    )
  }
}
await pair(() => fixture(narrow, run, allow))
