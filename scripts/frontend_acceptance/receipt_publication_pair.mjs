import assert from 'node:assert/strict'
import { api, button, check, field, fixture, narrow, pair } from './registry_fixture.mjs'
import { init, pending, send, permit, peers } from './receipt_targets_pair.mjs'
import { stage, until } from './interaction_pair.mjs'

const variant = process.env.RC_TASK_SCENARIO
const editor = (page) => field(page, '会话消息输入')
const refresh = (page) => button(page, '核对操作')
const review = (page) => button(page, '核对上次操作')
const message = (page, p) => page.locator('.message.user').filter({ hasText: p.text })
const settle = (page) =>
  page.evaluate(() => new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(done))))
const reads = (p) => [
  p.path + '/control',
  p.base + '/operations?' + new URLSearchParams({ threadId: p.thread }),
  api + 'targets',
]
async function controls(page, activate, a, b) {
  await page.evaluate(
    ({ a, b }) => {
      const original = window.fetch
      const latch = Promise.withResolvers()
      const data = (window.scopeSwitch = { release: latch.resolve, first: [], second: [] })
      window.fetch = async function (input, options) {
        const url = new URL(input, location.href).href
        if (options?.method !== 'GET') return Reflect.apply(original, this, arguments)
        const c = data.selected
        const n = (c === 'first' ? a : b).indexOf(url)
        if (n < 0 || !c || data[c][n]) return Reflect.apply(original, this, arguments)
        const sample = (data[c][n] = { signal: options.signal, started: performance.now() })
        const real = await Reflect.apply(original, this, arguments)
        if (!real.ok) return real
        const value = await real.clone().json()
        sample.valid =
          n === 0
            ? { target: value.targetId, epoch: value.epoch, thread: value.thread.id }
            : n === 1
              ? value.items.length === 0
              : value.items.length === 2 && value.items.every((t) => t.manageable)
        if (c === 'first') {
          await latch.promise
          sample.release = true
          return new Response(JSON.stringify(value), { headers: { 'Content-Type': 'application/json' } })
        }
        return real
      }
    },
    { a: reads(a), b: reads(b) },
  )
  const choose = async (p, which) => {
    const entry = p.row.locator('.thread-row')
    await entry.evaluate(
      (el, which) =>
        el.addEventListener('click', () => (window.scopeSwitch.selected = which), {
          once: true,
          capture: true,
        }),
      which,
    )
    await activate(entry)
    await page.waitForFunction((name) => [0, 1, 2].every((i) => window.scopeSwitch[name][i]?.valid), which)
  }
  const transcript = page.waitForResponse((r) => r.ok() && r.url().startsWith(a.path + '/transcript?'))
  await choose(a, 'first')
  await transcript
  const initial = await page.evaluate(() => window.scopeSwitch.first.map((s) => s.valid))
  assert.deepEqual(initial, [{ target: a.target, epoch: a.epoch, thread: a.thread }, true, true])
  if (narrow) await activate(button(page, '返回会话列表'))
  await choose(b, 'second')
  await page.locator('.chat .transcript').getByText('beta paired message', { exact: true }).waitFor()
  await until(() => editor(page).isEditable())
  const fresh = await page.evaluate(() => window.scopeSwitch.second.map((s) => s.valid))
  check(
    'W21-098',
    fresh[0].target === b.target &&
      fresh[0].epoch === b.epoch &&
      fresh[0].thread === b.thread &&
      fresh[1] &&
      fresh[2] &&
      (await page.evaluate(() => window.scopeSwitch.first.every((s) => !s.release))),
    '真实首次 H086、H067、H045 三份已读且均未交付。切换目标时另一组同号会话也读取自己的三项并得到授权。仅两空日志，未验证 30 条上限',
  )
  await editor(page).fill('beta stays')
  await page.evaluate(() => window.scopeSwitch.release())
  await page.waitForFunction(() => window.scopeSwitch.first.every((s) => s.release))
  await settle(page)
  check(
    'W21-163',
    (await page.evaluate(() => window.scopeSwitch.first.every((s) => s.signal.aborted))) &&
      (await editor(page).inputValue()) === 'beta stays' &&
      (await page
        .locator('.chat .transcript')
        .getByText('beta paired message', { exact: true })
        .isVisible()) &&
      !(await page.locator('.chat .transcript').getByText('alpha paired message', { exact: true }).count()) &&
      (await page.locator('button.send').isEnabled()),
    '切换同号跨目标会话后，旧三项真实控制读的信号均取消。旧响应迟交仍保留 beta 正文和新输入，未派发消息',
  )
}
function override({ urls, id, target, thread, variant }) {
  const native = window.fetch
  const trace = (window.messagePublication = { stage: 'initial', rounds: {} })
  const valid = (r) =>
    r?.operationId === id &&
    r.targetId === target &&
    r.threadId === thread &&
    r.action === 'message' &&
    r.state === 'unknown' &&
    !r.reviewed
  window.fetch = async function (input, options) {
    const url = new URL(input, location.href).href,
      i = urls.indexOf(url)
    if (i < 0 || options?.method !== 'GET') return Reflect.apply(native, this, arguments)
    const stage = trace.stage
    const real = await Reflect.apply(native, this, arguments)
    if (!real.ok || stage === 'initial') return real
    const body = await real.clone().json()
    const op = i === 1 ? body.items?.find((v) => v.operationId === id) : i === 3 ? body : null
    const ok =
      i === 0
        ? body.thread.id === thread && body.targetId === target
        : i === 2
          ? body.items.some((v) => v.id === target && v.manageable)
          : valid(op)
    if (!ok) return real
    ;(trace.rounds[stage] ??= []).push(i)
    if (!op || stage === 'actual') return real
    op.state = 'awaiting_confirmation'
    if (stage === 'old' && i === 3) {
      if (variant === 'wrong') {
        op.action = 'settings'
        op.state = 'confirmed'
      } else op.state = 'submitting'
    }
    return new Response(JSON.stringify(body), { headers: { 'Content-Type': 'application/json' } })
  }
}
async function publish(page, activate, a) {
  await page.evaluate(override, {
    urls: [...reads(a), a.exact],
    id: a.op,
    target: a.target,
    thread: a.thread,
    variant,
  })
  const card = message(page, a)
  const mark = (state) => card.locator('.message-delivery[data-state="' + state + '"]')
  const reread = async (stage) => {
    await until(() => refresh(page).isEnabled())
    await page.evaluate((stage) => (window.messagePublication.stage = stage), stage)
    await activate(refresh(page))
    await page.waitForFunction(
      (stage) => [0, 1, 2, 3].every((i) => window.messagePublication.rounds[stage]?.includes(i)),
      stage,
    )
    await until(() => refresh(page).isEnabled())
    await settle(page)
  }
  await reread('waiting')
  await mark('awaiting_confirmation').waitFor()
  assert.ok(!(await review(page).count()) && (await pending(page, a)))
  await reread('old')
  const held =
    (await mark('awaiting_confirmation').isVisible()) &&
    (await pending(page, a)) &&
    !(await review(page).count()) &&
    (await page.locator('button.send').isDisabled()) &&
    (await editor(page).inputValue()) === a.text + ' draft'
  if (variant === 'wrong')
    check(
      'W17-216',
      held,
      '真实 H096 未知，受控将当前 H067 与 H068 标为待确认。第二次强刷同编号 H068 交付时改为设置已确认，原消息仍待确认、保留未决号及后续输入，未重发',
    )
  else
    check(
      'W21-158',
      held,
      '真实未知记录受控呈现待确认，后到同号 H068 显示提交中。原目标、代次和线程的消息气泡保持已采纳的待确认状态，未被旧状态覆盖',
    )
  await reread('actual')
  await review(page).waitFor()
  const real =
    (await mark('unknown').isVisible()) && (await pending(page, a)) && (await refresh(page).isEnabled())
  if (variant === 'earlier')
    check(
      'W21-099',
      real,
      '操作强刷核对同编号，真实 H068 为未人工核对的未知。保留本机记录和提示，仅一条，不外推并行多条和读取失败',
    )
  if (variant === 'wrong' && narrow)
    check(
      'W21-168',
      real && (await review(page).isVisible()),
      '手机轻点核对操作，放开受控前置的待确认状态。按同代次实读 H045、H067、H086、H068 后转为未知并出现核对上次操作',
    )
  else assert.ok(real)
}
async function epoch(page, activate, a, versions) {
  if (narrow) await activate(button(page, '返回会话列表'))
  await stage('offline')
  await a.row.waitFor({ state: 'detached' })
  // A reconnecting active projection can initially be empty. Verify the
  // loaded ID and allow another catalogue round after the first history.
  const history = page.waitForResponse((r) => r.ok() && r.url().startsWith(a.base + '/threads?'))
  const [live] = await Promise.all([
    page.waitForResponse(
      async (r) => {
        if (!r.ok() || r.url() !== a.base + '/active-threads') return false
        const body = await r.json().catch(() => null)
        return body?.targetId === a.target && body.epoch !== a.epoch && body.loadedIds?.includes(a.thread)
      },
      { timeout: 18000 },
    ),
    stage('rotate'),
    history.then(() => stage('scan')),
  ])
  const fresh = await until(() => versions()?.[a.target]?.epoch !== a.epoch && versions()?.[a.target]?.epoch)
  assert.equal((await live.json()).epoch, fresh)
  const old = { ...a }
  a.epoch = fresh
  const row = page
    .locator('.thread-entry')
    .filter({ has: page.getByText('renewed current', { exact: true }) })
  await row.waitFor()
  const ctrl = page.waitForResponse((r) => r.ok() && r.url() === a.path + '/control')
  await activate(row.locator('.thread-row'))
  const data = await (await ctrl).json()
  assert.ok(data.epoch === fresh && data.thread.id === a.thread && (await pending(page, old)))
  await review(page).waitFor()
  await editor(page).fill('new epoch draft')
  const dialog = page.getByRole('dialog', { name: '会话操作记录' })
  await activate(review(page))
  const entry = dialog.locator('.operation-history-item')
  await entry.getByText(a.op, { exact: true }).waitFor()
  const exact = a.op.replaceAll('-', '').toUpperCase()
  const url = a.base + '/operations/' + exact
  let changed = false
  await page.route(
    url,
    async (route) => {
      if (route.request().method() !== 'GET') return route.abort()
      const raw = await route.fetch({ maxRedirects: 0, maxRetries: 0 })
      const body = await raw.json()
      changed =
        raw.ok() &&
        body.operationId === a.op &&
        body.action === 'message' &&
        body.targetId === a.target &&
        body.threadId === a.thread &&
        body.state === 'unknown' &&
        !body.reviewed
      if (!changed) return route.abort()
      return route.fulfill({ json: { ...body, state: 'rejected' } })
    },
    { times: 1 },
  )
  await field(dialog, '操作 ID').fill(exact)
  await activate(button(dialog, '按 ID 查询'))
  await entry.getByText('已拒绝', { exact: true }).waitFor()
  await activate(button(dialog, '关闭操作记录'))
  await settle(page)
  check(
    'W17-217',
    changed &&
      !(await pending(page, old)) &&
      (await editor(page).inputValue()) === 'new epoch draft' &&
      !(await page.getByText('操作未执行。', { exact: true }).count()) &&
      !(await message(page, a).count()),
    '临时目标换代后同会话按号核对旧输入。H068 原始结果未知，仅交付时改为明确拒绝，旧定位清除，新代次不显示拒绝原因，保留新输入。未测真实原生拒绝',
  )
}
async function run(page, writes, activate) {
  const versions = await init(page, activate)
  const [a, b] = peers
  if (variant === 'switch') await controls(page, activate, a, b)
  else {
    await send(page, activate, a)
    if (variant === 'epoch') await epoch(page, activate, a, versions)
    else if (variant === 'guard') await guard(page, activate, a, b)
    else await publish(page, activate, a)
  }
  assert.equal(writes.filter((u) => u.endsWith('/messages')).length, variant === 'switch' ? 0 : 1)
}
await pair(() => fixture(narrow, run, permit))

// Only a compact manual lookup uses this spelling. The scheduler reads the
// hyphenated original and can therefore never consume the controlled response.
async function checkShape(page, activate, a) {
  const id = a.op.replaceAll('-', '').toUpperCase()
  const url = a.base + '/operations/' + id
  const dialog = page.getByRole('dialog', { name: '会话操作记录' })
  const entry = dialog.locator('.operation-history-item')
  const alert = dialog.getByRole('alert')
  await activate(review(page))
  await entry.getByText(a.op, { exact: true }).waitFor()
  await activate(field(dialog, '仅当前会话'))
  await entry.getByText(a.thread, { exact: true }).waitFor()
  await field(dialog, '操作 ID').fill(id)
  async function lookup(replacement, search = false) {
    let verified = false
    await page.route(
      url,
      async (route) => {
        if (route.request().method() !== 'GET') return route.abort()
        const real = await route.fetch({ maxRetries: 0, maxRedirects: 0 })
        const data = await real.json()
        verified =
          real.ok() &&
          data.operationId === a.op &&
          data.targetId === a.target &&
          data.threadId === a.thread &&
          data.action === 'message' &&
          data.state === 'unknown' &&
          !data.reviewed
        if (!verified) return route.abort()
        return route.fulfill({ json: { ...data, ...replacement } })
      },
      { times: 1 },
    )
    await activate(button(dialog, search ? '按 ID 查询' : '刷新操作记录'))
    await until(() => verified)
    await until(() => button(dialog, '刷新操作记录').isEnabled())
    await settle(page)
    assert.ok(await pending(page, a))
  }
  await lookup({ threadId: null }, true)
  const redacted =
    (await entry.getByText('结果未知', { exact: true }).isVisible()) &&
    !(await entry.getByText(a.thread, { exact: true }).count()) &&
    (await entry.getByText(a.op, { exact: true }).isVisible())
  const refused = async () => !(await entry.count()) && (await alert.innerText()) === '操作记录范围不匹配。'
  await lookup({ threadId: null, state: 'confirmed' })
  check(
    'W21-129',
    redacted && (await refused()),
    'H068 原始消息是本页未决且有会话号。交付时改为无会话号的未知得到脱敏行，同样形态的确认则拒收，保持原定位。未对后端脱敏策略作推断',
  )
  await lookup({ state: 'future_status' })
  check(
    'W21-130',
    await refused(),
    '保留目标、会话、动作、编号和已核对标志，仅把原 H068 的状态改为未识别值，按号查询显示不匹配且无记录，日志仍在',
  )
  await lookup({})
  await entry.getByText(a.thread, { exact: true }).waitFor()
  assert.ok(!(await alert.count()) && (await entry.getByText('结果未知', { exact: true }).isVisible()))
  await activate(button(dialog, '关闭操作记录'))
}

// Preserve the original operation everywhere. Changes apply only to the
// browser delivery of valid reads, never to the POST or native target.
function observeManual({ urls, target, thread, id, epoch }) {
  const native = window.fetch
  const probe = (window.receiptGuard = { round: 0, rows: [] })
  const exact = (v) =>
    v?.operationId === id &&
    v.threadId === thread &&
    v.targetId === target &&
    v.action === 'message' &&
    v.state === 'unknown' &&
    !v.reviewed
  window.fetch = async function (input, options) {
    const url = new URL(input, location.href).href
    const i = urls.indexOf(url),
      row = probe.rows.at(-1)
    if (!row || options?.method !== 'GET' || i < 0) return Reflect.apply(native, this, arguments)
    const real = await Reflect.apply(native, this, arguments)
    if (!real.ok) return real
    const data = await real.clone().json()
    if (
      i === 0
        ? data.targetId !== target || data.epoch !== epoch || data.thread.id !== thread
        : i === 1
          ? !data.items.some(exact)
          : i === 2
            ? !data.items.some((t) => t.id === target && t.manageable && t.connectionState === 'online')
            : !exact(data)
    )
      return real
    const respond = (d, status = 200) =>
      new Response(JSON.stringify(d), { status, headers: { 'Content-Type': 'application/json' } })
    row.reads[i] = true
    if (i === 0 && row.failure) return respond({ detail: '合成控制读取失败' }, 403)
    if (i === 0 && row.mark) {
      data.thread.needsAttention = data.thread.blockingAttention = true
      return respond(data)
    }
    if (i !== 3) return real
    row.after ||= [0, 1, 2].every((n) => row.reads[n])
    return respond({ ...data, ...row.change })
  }
}

async function guard(page, activate, a, b) {
  await checkShape(page, activate, a)
  await page.evaluate(observeManual, {
    urls: [...reads(a), a.exact],
    target: a.target,
    thread: a.thread,
    id: a.op,
    epoch: a.epoch,
  })
  const manual = async (change, mark = false, failure = false) => {
    await until(() => refresh(page).isEnabled())
    await refresh(page).evaluate(
      (el, opts) => {
        el.addEventListener(
          'click',
          () => {
            const p = window.receiptGuard
            p.rows.push({ ...opts, reads: [], round: ++p.round })
          },
          { capture: true, once: true },
        )
      },
      { change, mark, failure },
    )
    const next = await page.evaluate(() => window.receiptGuard.round + 1)
    await activate(refresh(page))
    await page.waitForFunction((n) => {
      const row = window.receiptGuard.rows.at(-1)
      return row?.round === n && [0, 1, 2].every((i) => row.reads[i]) && (row.failure || row.after)
    }, next)
    await until(async () => !(await refresh(page).count()) || (await refresh(page).isEnabled()))
    await settle(page)
  }
  const unchanged = async () =>
    (await pending(page, a)) &&
    (await refresh(page).isEnabled()) &&
    (await review(page).isVisible()) &&
    (await page.locator('button.send').isDisabled()) &&
    (await editor(page).inputValue()) === a.text + ' draft' &&
    (await message(page, a).locator('.message-delivery[data-state="unknown"]').isVisible())
  const probes = [
    { action: 'interrupt' },
    { action: '', state: 'rejected' },
    { action: null, state: 'rejected' },
    { threadId: 'another-thread' },
    { targetId: b.target },
    { operationId: '0'.repeat(32) },
  ]
  let kept = 0
  for (const change of probes) {
    await manual({ state: 'confirmed', ...change }, !!change.operationId)
    if (await unchanged()) kept++
  }
  check(
    'W17-077',
    kept === probes.length && (await page.evaluate(() => window.receiptGuard.round === 6)),
    'H096 真实未知，逐次按原编号实读 H068，仅在交付时改成异动作、空动作、空值动作、异会话、异目标或异操作号的终态。六次均保留原未决预览、后续输入及核对入口',
  )
  const alert = page.locator('.composer [role="alert"].error')
  const marked = async () => (await editor(page).getAttribute('placeholder')).startsWith('等待交互后发送')
  assert.ok(await marked())
  await manual({}, false, true)
  await alert.filter({ hasText: '合成控制读取失败' }).waitFor()
  const cleared = (await unchanged()) && !(await marked())
  await manual({ state: 'rejected' })
  await alert.filter({ hasText: '操作未执行。' }).waitFor()
  const refused =
    !(await pending(page, a)) &&
    !(await review(page).count()) &&
    !(await refresh(page).count()) &&
    (await editor(page).inputValue()) === a.text + ' draft'
  if (narrow) await activate(button(page, '返回会话列表'))
  await activate(b.row.locator('.thread-row'))
  await page.locator('.chat .transcript').getByText('beta paired message', { exact: true }).waitFor()
  check(
    'W21-007',
    cleared &&
      refused &&
      !(await alert.count()) &&
      !(await message(page, a).count()) &&
      (await editor(page).inputValue()) === '',
    '真实控制读取后先交付带等待标记的 H086，再交付 403。旧标记撤下，原未决未核销。按号 H068 受控拒绝后提示未执行，换到同会话号另一目标时原提示和输入均不显示',
  )
}
