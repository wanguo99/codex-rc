import assert from 'node:assert/strict'
import { api, narrow, pair, check } from './registry_fixture.mjs'
import { client, ids, one, stage, until, latest, completeIndex } from './interaction_pair.mjs'
const variant = process.env.RC_TASK_SCENARIO
const allow = ['ready', 'lost', 'mismatch', 'unresolved'].includes(variant)
const chosen = { answers: { value: ['Second'] } }
const expected = (request) => one(request.questions)?.question === 'Which value?'
const unknown = '操作结果待核对，请勿重复提交。'
async function waitForQuestion(p) {
  await completeIndex(p, (i) => one(one(i.items)?.pendingKeys) === p.first.key)
  await stage('retire')
  await completeIndex(p, (i) => !i.items.length)
  await p.dock.waitFor({ state: 'detached' })
  await stage('ask')
  const view = await latest(p, expected)
  const q = one(view.pending)
  await completeIndex(p, (i) => one(one(i.items)?.pendingKeys) === q.key)
  await p.dock.getByText('Which value?', { exact: true }).first().waitFor()
  await p.activate(p.dock.locator('.interaction-banner-main'))
  const option = p.dock.locator('.option').filter({ hasText: 'Second' })
  await until(() => option.isEnabled())
  return { q, option }
}
function observe(el, { reads, submit, variant, threadId, targetId, epoch, key, version }) {
  const state = (window.responseTrace = { started: false, seen: [], count: 0, altered: false })
  el.addEventListener('click', () => (state.started = true), { capture: true, once: true })
  const gate = Promise.withResolvers()
  const isolated = variant === 'mismatch' || variant === 'unresolved'
  window.releaseReceiptGate = gate.resolve
  const native = window.fetch
  window.fetch = async function (input, options) {
    const href = new URL(input, location.href).href
    if (!state.started) return Reflect.apply(native, this, arguments)
    // Once the original answer leaves, temporarily defer fresh pending
    // lists and detail. Otherwise the server may retire the card through
    // an independent channel before the first H068 can be inspected.
    if (
      isolated &&
      state.count &&
      options?.method === 'GET' &&
      (href === reads[0] || href === reads[2].split('/operations?')[0] + '/pending')
    ) {
      state.deferred = (state.deferred ?? 0) + 1
      await gate.promise
    }
    if (href === submit && options?.method === 'POST') {
      state.complete = [0, 1, 2, 3].every((n) => state.seen.includes(n))
      state.count++
      const reply = await Reflect.apply(native, this, arguments)
      if (variant !== 'ready') {
        await reply.arrayBuffer()
        throw new TypeError('synthetic lost reply')
      }
      return reply
    }
    if (
      (variant === 'mismatch' || variant === 'unresolved') &&
      options?.method === 'GET' &&
      href.startsWith(reads[2].split('?')[0] + '/') &&
      !state.replaced
    ) {
      const reply = await Reflect.apply(native, this, arguments)
      if (!reply.ok) return reply
      const data = await reply.clone().json()
      if (
        data.state !== 'awaiting_confirmation' ||
        data.targetId !== targetId ||
        data.threadId !== threadId ||
        data.action !== 'interaction' ||
        data.reviewed
      )
        return reply
      if (variant === 'mismatch') {
        data.operationId = crypto.randomUUID()
        data.state = 'confirmed'
      } else data.state = 'unknown'
      state.replaced = true
      return new Response(JSON.stringify(data), { headers: { 'Content-Type': 'application/json' } })
    }
    const i = reads.indexOf(href)
    if (i < 0 || options?.method !== 'GET' || state.seen.includes(i))
      return Reflect.apply(native, this, arguments)
    const r = await Reflect.apply(native, this, arguments)
    if (!r.ok) return r
    const data = await r.clone().json()
    if (i === 0) {
      const request = data.pending?.[0]
      if (
        data.targetId !== targetId ||
        data.epoch !== epoch ||
        data.threadId !== threadId ||
        data.pendingUncertain ||
        !data.attached ||
        request?.key !== key ||
        request.contextVersion !== version
      )
        return r
    } else if (
      i === 1 &&
      !(data.targetId === targetId && data.epoch === epoch && data.thread.id === threadId)
    )
      return r
    else if (i === 2 && data.items?.length !== 0) return r
    else if (
      i === 3 &&
      !data.items?.some((t) => t.id === targetId && t.manageable && t.connectionState === 'online')
    )
      return r
    state.seen.push(i)
    if (variant === 'uncertain' && i === 0) data.pendingUncertain = true
    else if (variant === 'recent' && i === 2)
      data.items = [
        { threadId, targetId, operationId: '', state: 'unknown', action: 'interaction', reviewed: false },
      ]
    else if (variant === 'option' && i === 0) {
      const option = data.pending[0].questions[0].options[1]
      if (option.label !== 'Second') return r
      option.label = 'Changed'
    } else return r
    state.altered = true
    return new Response(JSON.stringify(data), { headers: { 'Content-Type': 'application/json' } })
  }
}
async function recorded(p, id) {
  return p.page.evaluate(
    ({ target, epoch, threadId, id }) => {
      const keys = Object.keys(sessionStorage).filter((k) => k.startsWith('codex-rc.unified.operations.'))
      if (!keys.length) return false
      const records = JSON.parse(sessionStorage.getItem(keys[0]))
      return (
        keys.length === 1 &&
        records.some(
          (r) =>
            r.id === id &&
            r.target === target &&
            r.epoch === epoch &&
            r.threadId === threadId &&
            r.action === 'interaction' &&
            Object.keys(r).sort().join() === 'action,epoch,id,target,threadId',
        )
      )
    },
    { target: p.target, epoch: p.epoch, threadId: p.thread, id },
  )
}
async function run(p) {
  const { page, dock } = p
  const { q, option } = await waitForQuestion(p)
  const reads = [
    p.path + '/interactions',
    p.path + '/control',
    p.base + '/operations?' + new URLSearchParams({ threadId: p.thread }),
    api + 'targets',
  ]
  const submit = reads[0] + '/' + encodeURIComponent(q.key) + '/responses'
  await option.evaluate(observe, {
    reads,
    submit,
    variant,
    threadId: p.thread,
    targetId: p.target,
    epoch: p.epoch,
    key: q.key,
    version: q.contextVersion,
  })
  const proof = () => page.evaluate(() => window.responseTrace)
  const receipt = (r, id) =>
    r.operationId === id &&
    r.targetId === p.target &&
    r.threadId === p.thread &&
    r.action === 'interaction' &&
    !r.reviewed
  const notices = dock.getByRole('status')
  const alerts = dock.getByRole('alert')
  const unique = () => p.outgoing.length === 1 && ids.size === 1 && !p.armed
  const final = []
  if (!allow) {
    await p.activate(option)
    const error = variant === 'recent' ? '操作记录范围不匹配。' : '请求已处理或内容已变化，请重新核对。'
    await notices.filter({ hasText: error }).first().waitFor()
    await p.activate(dock.locator('.interaction-banner-main'))
    await alerts.filter({ hasText: error }).first().waitFor()
    const state = await proof()
    check(
      { uncertain: 'W18-750', recent: 'W18-751', option: 'W18-761' }[variant],
      state.altered && !state.count && !ids.size && !p.outgoing.length && (await p.dot.isVisible()),
      {
        uncertain: '已实读 H091 后受控改为未核实，最终预检阻断，不发答案。未验草稿内部状态',
        recent: '已实读 H067 空列表后受控加入同会话空操作号，提示记录范围不匹配并停止提交',
        option: '已实读 H091 后只改第二选项名称，原键和版本未变，内容复查拒绝投递旧答案',
      }[variant],
    )
  } else {
    const responses = []
    page.on('response', (r) => {
      if (!r.ok() || r.request().method() !== 'GET') return
      if (r.url().startsWith(p.base + '/operations/')) responses.push(r)
      if (r.url().startsWith(p.base + '/operations')) final.push(r)
    })
    const reply = page.waitForResponse(submit)
    p.armed = { ...q, body: chosen }
    await p.activate(option)
    const answer = await reply
    const value = await answer.json()
    const state = await proof()
    const { operationId: id } = one(p.outgoing)
    await stage('received')
    check(
      'W18-752',
      state.complete &&
        !state.altered &&
        state.count === 1 &&
        unique() &&
        answer.ok() &&
        receipt(value, id) &&
        value.state === 'awaiting_confirmation',
      '单个合成结构题，按同目标、代次、Thread、原键与已展示版本完成 H091、086、067、045 预检，再单发固定选项，原生端只收到一条该题答复',
    )
    if (variant !== 'ready') {
      await notices.filter({ hasText: unknown }).first().waitFor()
      await p.activate(dock.locator('.interaction-banner-main'))
      await alerts.filter({ hasText: unknown }).first().waitFor()
      if (variant === 'lost')
        check(
          'W18-634',
          unique() &&
            (await recorded(p, id)) &&
            (await p.dot.isVisible()) &&
            !(await dock.locator('.option:enabled').count()),
          'H092 已实发，受控丢弃回包后，紧凑状态和展开警报均提示结果待核对，选择锁定且红点仍在',
        )
    } else await dock.waitFor({ state: 'detached' })
    const first = await until(() => responses[0])
    const rec = await first.json()
    const ok =
      first.ok() &&
      receipt(rec, id) &&
      rec.state === 'awaiting_confirmation' &&
      (await recorded(p, id)) &&
      (await p.dot.isVisible()) &&
      unique()
    if (variant === 'ready')
      check(
        'W18-770',
        ok,
        '真实 H092 回执待确认，暂收起原窗但仍保留红点。后台自动 H068 按同号查回未确认记录，无重复答复',
      )
    else if (variant === 'lost')
      check(
        'W18-769',
        ok,
        '受控丢失首次 H092 回包后，保留原范围、操作号和动作，H068 自动查到真实待确认回执，不重发答案',
      )
    else {
      await page.waitForFunction(() => window.responseTrace.replaced)
      await page.evaluate(() => new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r))))
      const deferred = (await proof()).deferred
      check(
        variant === 'mismatch' ? 'W18-771' : 'W18-774',
        !!deferred &&
          ok &&
          (await recorded(p, id)) &&
          (await alerts.filter({ hasText: unknown }).first().isVisible()) &&
          !(await dock.locator('.option:enabled').count()),
        (variant === 'mismatch' ? '不同操作号的已确认回执' : '同操作号未人工核对的未知结果') +
          '。暂缓后续待办与详情读取，仅在首次真实 H068 后受控替换。原操作和提示仍在，答题保持锁定。未核对其他内部刷新次数',
      )
      await page.evaluate(() => window.releaseReceiptGate())
    }
  }
  await stage('complete')
  await completeIndex(p, (i) => !i.items.length)
  await p.dot.waitFor({ state: 'detached' })
  await dock.waitFor({ state: 'detached' })
  assert.ok(ids.size === (allow ? 1 : 0) && p.outgoing.length === ids.size)
  if (variant === 'ready') {
    const { operationId: id } = one(p.outgoing)
    const confirmed = await until(async () => {
      for (const r of final) {
        const data = await r.json().catch(() => null)
        if (data && (data.items ?? [data]).some((row) => receipt(row, id) && row.state === 'confirmed'))
          return true
      }
    })
    await until(async () => !(await recorded(p, id)))
    check(
      'W18-772',
      confirmed && unique() && !(await recorded(p, id)) && !(await p.dot.count()),
      '合成源稍后解决，真实同号回执转已确认，索引完整退场，原操作标记与待办解除。未验独立关闭',
    )
  }
}
await pair(() => client(narrow, run))
