// Only the Python parent starts this fixture. No target, account or API inputs are accepted.
import assert from 'node:assert/strict'
import { connect } from 'node:net'
import { setTimeout as wait } from 'node:timers/promises'
import {
  api,
  origin,
  password,
  narrow,
  mode,
  button,
  login,
  fixture,
  pair,
  check,
} from './registry_fixture.mjs'
import { heldResponse } from './held_response.mjs'
const one = (list) => (list?.length === 1 ? list[0] : null)
const token = (s) => /^[0-9a-f]{64}$/.test(s)
const ids = new Set()
async function until(test) {
  const deadline = performance.now() + 14000
  do {
    const value = await test()
    if (value) return value
    await wait(35)
  } while (performance.now() < deadline)
  throw Error('condition not met')
}
async function stage(name) {
  const path = process.env.RC_TEST_INTERACTION_PIPE
  assert.ok(path?.endsWith('/steps.sock'))
  const socket = connect({ path })
  socket.setTimeout(5000, () => socket.destroy(new Error('step timeout')))
  socket.end(name + '\n')
  let result = ''
  for await (const chunk of socket) result += chunk
  assert.equal(result, 'ok')
}
function sameScope(s, peer) {
  return s?.target === peer.target && s.epoch === peer.epoch && s.threadId === peer.thread
}
function watch(ws, peer) {
  const state = { closed: false }
  peer.streams.push(state)
  ws.on('close', () => (state.closed = true))
  ws.on('framesent', ({ payload }) => {
    const msg = JSON.parse(payload)
    if (msg.type === 'transcript.subscribe') state.selected = msg.scope
  })
  ws.on('framereceived', ({ payload }) => {
    const msg = JSON.parse(payload)
    if (msg.type === 'targets.changed' && msg.schemaVersion === 2) state.versions = msg.targets
  })
}

function permit(peer, req) {
  if (!peer.path) return false
  const url = req.url()
  if (req.method() === 'POST') {
    const pending = peer.armed
    if (!pending || url !== peer.path + '/interactions/' + encodeURIComponent(pending.key) + '/responses')
      return false
    const { operationId, connectionEpoch, contextVersion, ...data } = req.postDataJSON()
    if (
      !operationId ||
      ids.has(operationId) ||
      connectionEpoch !== peer.epoch ||
      contextVersion !== pending.contextVersion
    )
      return false
    if (JSON.stringify(data) !== JSON.stringify(pending.body)) return false
    ids.add(operationId)
    peer.armed = null
    peer.outgoing.push({ operationId, data })
    return true
  }
  if (req.method() !== 'PATCH') return false
  if (url === peer.base + '/preferences') {
    const { connectionEpoch, scope, revision, data } = req.postDataJSON()
    return (
      connectionEpoch === peer.epoch &&
      !!scope &&
      Number.isSafeInteger(revision) &&
      Object.keys(data).sort().join() === 'manualOrder,pins,seen' &&
      !data.pins.length &&
      !data.manualOrder.length &&
      Object.keys(data.seen).length === 1 &&
      !!data.seen[peer.thread]
    )
  }
  if (!url.startsWith(peer.path + '/reading?')) return false
  const params = new URL(url).searchParams
  return params.get('epoch') === peer.epoch && !!params.get('scope') && params.get('archived') === 'false'
}

function client(touch, run) {
  const peer = { streams: [], outgoing: [], details: [], indices: [] }
  return fixture(
    touch,
    async (page, writes, activate) => {
      peer.page = page
      peer.activate = activate
      peer.writes = writes
      await page.addInitScript(() => {
        window.WebSocket = new Proxy(window.WebSocket, {
          construct(Native, args) {
            if (args[0] !== 'wss://' + location.host + '/api/v2/events') throw Error('unexpected socket')
            const ws = new Native(...args)
            window.closePairStream = () => ws.close()
            return ws
          },
        })
      })
      page.on('websocket', (ws) => watch(ws, peer))
      page.on('response', (r) => {
        if (!r.ok() || r.request().method() !== 'GET') return
        if (r.url().endsWith('/interactions')) peer.details.push(r)
        if (r.url().endsWith('/pending')) peer.indices.push(r)
      })
      const targets = heldResponse(page.waitForResponse(api + 'targets'))
      await page.goto(origin)
      const session = await login(page, 'admin', password, activate)
      peer.device = session.deviceId
      const target = one((await (await targets()).json()).items)
      peer.target = target.id
      peer.base = api + 'targets/' + encodeURIComponent(target.id)
      peer.row = page
        .locator('.thread-entry')
        .filter({ has: page.getByText('alpha current', { exact: true }) })
      peer.dot = peer.row.locator('.red-dot.big')
      peer.dock = page.locator('.interaction-dock')
      await peer.dot.waitFor()
      peer.thread = await peer.row.getAttribute('data-thread-id')
      peer.path = peer.base + '/threads/' + encodeURIComponent(peer.thread)
      const initial = await latest(peer)
      peer.epoch = initial.epoch
      peer.first = one(initial.pending)
      await button(peer.dock, '拒绝').waitFor()
      await run(peer)
    },
    (req) => permit(peer, req),
  )
}
async function latest(peer, ready = () => true) {
  return until(async () => {
    const r = peer.details.at(-1)
    if (!r || r.url() !== peer.path + '/interactions') return
    const v = await r.json().catch(() => null)
    if (
      v?.targetId === peer.target &&
      v.threadId === peer.thread &&
      v.attached &&
      !v.pendingUncertain &&
      v.needsAttention &&
      one(v.pending) &&
      ready(v.pending[0])
    )
      return v
  })
}
async function completeIndex(peer, test) {
  return until(async () => {
    const r = peer.indices.at(-1)
    if (!r || r.url() !== peer.base + '/pending') return
    const index = await r.json().catch(() => null)
    const version = peer.streams.at(-1)?.versions?.[peer.target]
    if (
      index?.complete &&
      index.targetId === peer.target &&
      index.epoch === peer.epoch &&
      version?.epoch === peer.epoch &&
      Number.isSafeInteger(index.revision) &&
      index.revision >= version.revision &&
      test(index)
    )
      return index
  })
}
async function cancelAndObserve(peer, step) {
  const previous = peer.indices.length
  await stage(step)
  await until(() => peer.indices.length > previous)
  await completeIndex(peer, (index) => index.items.length === 0)
  await peer.row.waitFor({ state: 'attached' })
  await peer.dot.waitFor({ state: 'detached' })
}
async function open(peer) {
  await peer.activate(peer.row.locator('.thread-row'))
  await peer.page.locator('.chat .transcript').getByText('alpha paired message', { exact: true }).waitFor()
  await until(() => sameScope(peer.streams.at(-1).selected, peer))
}
async function cleared(a, b) {
  for (const peer of [a, b]) {
    await peer.dock.waitFor({ state: 'detached' })
    await peer.dot.waitFor({ state: 'detached' })
  }
  return true
}
// A context version can be bound to a device. Compare versions only within that device.
const peersAgree = (v, w) =>
  !!v && !!w && v.key === w.key && v.method === w.method && token(v.contextVersion) && token(w.contextVersion)
async function prompt(a, b, title) {
  const read = async (peer) => {
    const view = await latest(peer, (r) => one(r.questions)?.question === title)
    await peer.dock.getByText(title, { exact: true }).first().waitFor()
    return view.pending[0]
  }
  const [left, right] = await Promise.all([read(a), read(b)])
  assert.ok(peersAgree(left, right))
  return [left, right]
}
async function choose(peer, choice) {
  await peer.activate(peer.dock.locator('.interaction-banner-main'))
  await peer.activate(peer.dock.locator('.option').filter({ hasText: choice }))
}
const answer = (value) => ({ answers: { value: [value] } })
async function submit(peer, request, body, action, interrupt) {
  const url = peer.path + '/interactions/' + encodeURIComponent(request.key) + '/responses'
  peer.armed = { ...request, body }
  const held = Promise.withResolvers()
  if (interrupt) {
    await peer.page.route(
      url,
      async (route) => {
        try {
          const req = route.request()
          // This exact page route takes precedence over the shared fixture guard.
          if (
            req.method() !== 'POST' ||
            req.url() !== url ||
            new URL(url).origin !== origin ||
            !permit(peer, req)
          )
            throw Error('unexpected response request')
          peer.writes.push(url)
          await interrupt()
          await route.continue()
          held.resolve()
        } catch (error) {
          await route.abort().catch(() => {})
          held.reject(error)
        }
      },
      { times: 1 },
    )
  }
  const [actual] = await Promise.all([
    peer.page.waitForResponse(url, { timeout: 30000 }),
    action(),
    interrupt ? held.promise : null,
  ])
  const record = await actual.json()
  const posted = peer.outgoing.at(-1)
  assert.ok(!peer.armed && posted && actual.request().method() === 'POST')
  const receipt =
    actual.ok() &&
    record.operationId === posted.operationId &&
    record.targetId === peer.target &&
    record.threadId === peer.thread &&
    record.action === 'interaction' &&
    record.reviewed === false
  if (interrupt)
    return {
      refused:
        actual.status() === 409 && record.phase === 'before_dispatch' && record.nextAction === 'correct'
          ? record.code
          : null,
      rejected: actual.status() === 200 && receipt && record.state === 'rejected',
    }
  return receipt && ['confirmed', 'awaiting_confirmation'].includes(record.state)
}

export async function verify(a, b, requiresRevision = mode === 'python') {
  check(
    'FE7-devices',
    a.device &&
      b.device &&
      a.device !== b.device &&
      a.target === b.target &&
      a.thread === b.thread &&
      a.epoch === b.epoch &&
      peersAgree(a.first, b.first) &&
      a.first.method === 'item/commandExecution/requestApproval',
    '两个独立设备的真实登录命中同一目标、代次、原生会话和一条待审批请求',
  )
  const index = await completeIndex(a, (i) => one(i.items))
  const summary = one(index.items)
  check(
    'W18-660',
    index.targetId === a.target &&
      index.epoch === a.epoch &&
      summary?.threadId === a.thread &&
      one(summary.pendingKeys) === a.first.key &&
      summary.pendingCount === 1 &&
      (await a.dot.isVisible()),
    '打开会话前，同一代次最新完整待办索引中的唯一请求与会话红点相符',
  )
  const reads = [a.details.length, b.details.length]
  await stage('replay')
  const replayed = await Promise.all(
    [a, b].map(async (peer, i) => {
      await until(() => peer.details.length > reads[i])
      const current = one((await latest(peer)).pending)
      return (
        current.key === peer.first.key &&
        current.contextVersion === peer.first.contextVersion &&
        (await peer.page.locator('.interaction-stack-preview').count()) === 0
      )
    }),
  )
  check(
    'FE7-replay',
    replayed.every(Boolean) && ids.size === 0,
    '合成 Daemon 重放同一审批后，两端重新核对仍各一条且版本未变，无副卡或自动应答',
  )
  const source = a.dock.locator('.interaction-banner-title')
  check(
    'W18-272',
    (await a.dock.getAttribute('role')) === 'region' &&
      (await a.dock.getAttribute('aria-label')) === '待处理交互' &&
      (await source.getAttribute('aria-live')) === 'polite' &&
      (await source.innerText()).includes('alpha current') &&
      (await a.dock.locator('.red-dot').count()) === 1,
    '单项浮窗以 region 呈现，礼貌播报合成来源并保留单个红点',
  )
  await Promise.all([open(a), open(b)])
  check(
    'FE7-read',
    (await a.dot.count()) === 1 &&
      (await b.dot.count()) === 1 &&
      (await a.dock.count()) === 1 &&
      (await b.dock.count()) === 1 &&
      ids.size === 0,
    '两端订阅同一会话并阅读正文后待办仍在，未发送响应',
  )
  const before = a.streams.at(-1)
  const previousRead = a.details.length
  await a.page.evaluate(() => window.closePairStream())
  await until(() => before.closed && a.streams.at(-1) !== before && sameScope(a.streams.at(-1).selected, a))
  const next = a.streams.at(-1)
  await until(() => a.details.length > previousRead)
  const fresh = await latest(a)
  check(
    'FE7-reconnect',
    next.versions?.[a.target]?.epoch === a.epoch &&
      !next.closed &&
      peersAgree(one(fresh.pending), a.first) &&
      one(fresh.pending).contextVersion === a.first.contextVersion &&
      (await a.dot.count()) === 1 &&
      (await button(a.dock, '拒绝').isEnabled()) &&
      ids.size === 0,
    '关闭首端 WSS 后恢复同一订阅和审批提示，未自动答复',
  )
  const declined = await submit(b, b.first, { choice: 'decline' }, () => b.activate(button(b.dock, '拒绝')))
  await cleared(a, b)
  await stage('declined')
  check(
    'W18-764',
    declined && ids.size === 1 && b.outgoing.length === 1 && b.outgoing[0].data.choice === 'decline',
    '第二端明确拒绝，核对审批版本、代次、唯一操作号及合成 Daemon 的单条拒绝结果',
  )
  check(
    'W18-631',
    (await a.dot.count()) === 0 && (await a.dock.count()) === 0 && !a.outgoing.length,
    '首端接收另一客户端的审批完成状态，撤下浮窗和红点，未代答',
  )
  await stage('ask')
  const [question] = await prompt(a, b, 'Which value?')
  const answered = await submit(a, question, answer('Second'), () => choose(a, 'Second'))
  await cleared(a, b)
  await stage('answered')
  check(
    'W18-765',
    answered && ids.size === 2 && a.outgoing.length === 1 && a.outgoing[0].data.answers.value[0] === 'Second',
    '首端选择结构化题的第二个选项，核对绑定的真实回执和合成 Daemon 收到的唯一分题答案',
  )
  check(
    'W18-647',
    (await b.dot.count()) === 0 && (await b.dock.count()) === 0 && b.outgoing.length === 1,
    '问答完成后另一端也移走整组提示，未重复回复',
  )
  await stage('original')
  const [old, peerOld] = await prompt(a, b, 'Initial draft?')
  let revision
  const changed = await submit(
    a,
    old,
    answer('First'),
    () => choose(a, 'First'),
    async () => {
      await stage('revision')
      if (!requiresRevision) {
        // e568f091 rust/src/sessions.rs ignores an existing native request ID.
        // Never release a held answer while the daemon still owns this question.
        const oldRead = async () => {
          const mark = b.details.length
          await until(() => b.details.length > mark)
          const view = await latest(b)
          const item = one(view.pending)
          return (
            item.key === peerOld.key &&
            item.contextVersion === peerOld.contextVersion &&
            one(item.questions)?.question === 'Initial draft?'
          )
        }
        const first = await oldRead()
        const second = await oldRead()
        check(
          'FE7-RUST-BLOCKED-same-id',
          first && second && (await b.dock.getByText('Initial draft?', { exact: true }).first().isVisible()),
          'BLOCKED 同号换题后两次真实详情仍为旧题及原版本，未验证按新内容拒答，不放行旧题提交',
        )
        await cancelAndObserve(b, 'cancel')
      } else {
        const view = await latest(b, (r) => one(r.questions)?.question === 'Revised draft?')
        revision = one(view.pending)
      }
    },
  )
  if (!requiresRevision) {
    check(
      'FE7-RUST-cancel-before-dispatch',
      changed.refused === 'STALE_SCOPE',
      '仅在显式取消原生请求并确认另一端红点消失后释放旧答复，真实 HTTP 409 拒绝，无原生写入',
    )
  } else {
    check(
      'W18-768',
      changed.refused === 'INTERACTION_CHANGED' &&
        revision.key === old.key &&
        revision.contextVersion !== peerOld.contextVersion &&
        token(revision.contextVersion),
      '在首端旧回答送达服务前替换同键题干，另一端已读到新版本，真实 HTTP 409 明确阻止派发',
    )
    await stage('cancel')
  }
  await cleared(a, b)
  check(
    'FE7-cancel',
    ids.size === 3 && (await a.dot.count()) === 0 && (await b.dot.count()) === 0,
    '合成 Daemon 取消待处理的新修订，两个客户端均撤下提示',
  )
  await stage('expire')
  const [, expired] = await prompt(a, b, 'Retired question?')
  const stale = await submit(
    b,
    expired,
    answer('First'),
    () => choose(b, 'First'),
    async () => {
      await cancelAndObserve(a, 'resolved')
    },
  )
  await cleared(a, b)
  await stage('final')
  check(
    'FE7-expired',
    (requiresRevision ? stale.rejected : stale.refused === 'STALE_SCOPE') &&
      ids.size === 4 &&
      a.outgoing.length === 2 &&
      b.outgoing.length === 2 &&
      [a, b].every((peer) => peer.writes.filter((url) => url.endsWith('/responses')).length === 2),
    !requiresRevision
      ? '另一端已见请求退场后再释放在途旧回答，409 STALE_SCOPE，合成 Daemon 无新增响应'
      : '另一端已见请求退场后再释放在途旧回答，200 回执绑定正确操作和会话且状态为 rejected，合成 Daemon 无新增响应',
  )
}
export { client, ids, one, latest, open, completeIndex, cleared, submit, peersAgree, until, stage }
if (process.argv[1] === import.meta.filename)
  await pair(() => client(false, (a) => client(narrow, (b) => verify(a, b))))
