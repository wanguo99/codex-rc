// Isolated Python A only. Nothing replaces, delays or edits an HTTP response.
import assert from 'node:assert/strict'
import { randomUUID } from 'node:crypto'
import { check, mode, narrow, origin, pair, button } from './registry_fixture.mjs'
import {
  client,
  ids,
  one,
  open,
  cleared,
  completeIndex,
  latest,
  peersAgree,
  stage,
  until,
} from './interaction_pair.mjs'

const name = 'W18-363'
const qid = JSON.stringify(['request_user_input_async', name, 0])
const title = 'Prompt ' + name + '?'
const answer = { answers: { [qid]: ['First'] } }
const history = (p) => p.base + '/operation-history?' + new URLSearchParams({ threadId: p.thread })
const record = (p, id) => p.base + '/operations/' + encodeURIComponent(id)
const dialog = (p) => p.page.getByRole('dialog', { name: '会话操作记录', exact: true })
const mark = (p) => button(dialog(p), '已在原终端核对')
const same = (p, data, id, reviewed = false, state = 'unknown') =>
  data?.targetId === p.target &&
  data.threadId === p.thread &&
  data.action === 'interaction' &&
  data.operationId === id &&
  data.state === state &&
  data.reviewed === reviewed

async function pending(p) {
  const current = await latest(
    p,
    (r) => r.method === 'agentMessage/asyncQuestion' && one(r.questions)?.id === qid && !r.submitted,
  )
  const question = one(current.pending)
  assert.ok(
    current.epoch === p.epoch &&
      !question.blocking &&
      !question.responseDisabled &&
      one(question.questions).question === title,
  )
  if (p.question) {
    assert.equal(question.key, p.question.key)
    assert.equal(question.contextVersion, p.question.contextVersion)
  }
  await completeIndex(
    p,
    (v) =>
      one(v.items)?.pendingCount === 1 &&
      one(v.items[0].pendingKeys) === question.key &&
      v.items[0].threadId === p.thread,
  )
  await p.dot.waitFor({ state: 'attached' })
  return question
}

async function card(p, locked) {
  const banner = p.dock.locator('.interaction-banner-main')
  const panel = p.dock.locator('.request-card').filter({ hasText: title })
  await until(async () => (await banner.isVisible()) || panel.isVisible())
  if (await banner.isVisible()) await p.activate(banner)
  await panel.waitFor()
  const choices = panel.locator('.question button.option')
  const input = panel.locator('.question input')
  await until(
    async () =>
      (await choices.count()) === 2 &&
      (await choices.first().isDisabled()) === locked &&
      (await choices.last().isDisabled()) === locked &&
      (await input.isDisabled()) === locked,
  )
  if (locked) {
    await p.dock
      .getByText(/待核对/)
      .first()
      .waitFor()
    assert.equal(await panel.locator('.question button:enabled').count(), 0)
    assert.ok(await button(panel, '提交答案').isDisabled())
  }
  return choices.first()
}

async function journal(p, id) {
  return p.page.evaluate(
    ({ id, target, epoch, threadId }) => {
      const keys = Object.keys(sessionStorage).filter((k) => k.startsWith('codex-rc.unified.operations.'))
      return keys.some((k) =>
        JSON.parse(sessionStorage.getItem(k)).some(
          (r) =>
            r.id === id &&
            r.target === target &&
            r.epoch === epoch &&
            r.threadId === threadId &&
            r.action === 'interaction',
        ),
      )
    },
    { id, target: p.target, epoch: p.epoch, threadId: p.thread },
  )
}

async function submit(p, state) {
  const choice = await card(p, false)
  await choice.focus()
  assert.equal(await choice.getAttribute('aria-pressed'), 'true')
  p.armed = { ...p.question, body: answer }
  const [r] = await Promise.all([p.page.waitForResponse(p.submit), p.activate(choice)])
  const post = r.request().postDataJSON()
  assert.ok(
    !p.armed &&
      r.request().method() === 'POST' &&
      r.status() === 200 &&
      same(p, await r.json(), p.outgoing.at(-1).operationId, false, state),
  )
  await stage('op-' + Buffer.from(post.operationId.replaceAll('-', ''), 'hex').toString('base64url'))
  return post
}

// Permit exactly one specified write from this page. The normal fixture guard
// handles both user answers and every other request throughout the run.
async function once(p, url, body, trigger) {
  assert.equal(new URL(url).origin, origin)
  const allowed = Promise.withResolvers()
  await p.page.route(
    url,
    async (route) => {
      try {
        const req = route.request()
        assert.equal(req.method(), 'POST')
        assert.equal(req.url(), url)
        assert.equal(req.headers()['x-rc-device'], p.device)
        assert.deepEqual(req.postDataJSON(), body)
        p.writes.push(url)
        await route.continue()
        allowed.resolve()
      } catch (error) {
        await route.abort().catch(() => {})
        allowed.reject(error)
      }
    },
    { times: 1 },
  )
  const [response] = await Promise.all([p.page.waitForResponse(url), allowed.promise, trigger()])
  return response
}

// Two explicitly labelled API checks are separate from the two UI submissions.
function post(p, body) {
  return once(p, p.submit, body, () =>
    p.page.evaluate(
      async ({ url, body, device }) => {
        if (new URL(url).origin !== location.origin) throw Error('unexpected origin')
        const result = await fetch(url, {
          method: 'POST',
          credentials: 'same-origin',
          redirect: 'error',
          headers: { 'X-RC-Device': device, 'Content-Type': 'application/json' },
          body: JSON.stringify(body),
        })
        // Drain both replies in the requesting page before asking Playwright to read a copy.
        await result.json()
      },
      { url: p.submit, body, device: p.device },
    ),
  )
}

async function reconnect(p, id, reviewed) {
  const before = p.streams.at(-1)
  const details = p.details.length
  const indices = p.indices.length
  const list = p.base + '/operations?' + new URLSearchParams({ threadId: p.thread })
  const recent = []
  function receive(r) {
    if (before.closed && r.ok() && r.url() === list && r.request().method() === 'GET') recent.push(r)
  }
  p.page.on('response', receive)
  await p.page.evaluate(() => window.closePairStream())
  await until(
    () =>
      before.closed &&
      p.streams.at(-1) !== before &&
      p.streams.at(-1)?.versions?.[p.target]?.epoch === p.epoch &&
      p.streams.at(-1)?.selected?.threadId === p.thread &&
      p.details.length > details &&
      p.indices.length > indices &&
      recent.length,
  )
  p.page.off('response', receive)
  assert.ok(same(p, one((await recent.at(-1).json()).items), id, reviewed))
  await pending(p)
  await card(p, !reviewed)
  await p.activate(button(p.dock, '收起交互面板'))
}

async function rows(p, id, reviewed = false) {
  const control = reviewed ? button(dialog(p), '刷新操作记录') : button(p.page, '核对上次操作')
  await control.waitFor()
  const [response] = await Promise.all([p.page.waitForResponse(history(p)), control.press('Enter')])
  const result = await response.json()
  assert.ok(
    response.ok() &&
      response.request().method() === 'GET' &&
      result.nextCursor === null &&
      same(p, one(result.items), id, reviewed),
  )
  const item = dialog(p).locator('.operation-history-item')
  await item.getByText(id, { exact: true }).waitFor()
  await item.getByText('人工交互', { exact: true }).waitFor()
  await item.getByText(reviewed ? '结果未知 · 已人工核对' : '结果未知', { exact: true }).waitFor()
  assert.equal(await mark(p).count(), reviewed ? 0 : 1)
}

async function confirmReview(p, accept) {
  let expected = false
  p.page.once('dialog', async (d) => {
    expected =
      d.type() === 'confirm' && d.message() === '确认已在原终端核对该操作的实际结果？核对不会再次提交操作。'
    if (accept && expected) await d.accept()
    else await d.dismiss()
  })
  await p.activate(mark(p))
  assert.ok(expected)
}

async function verifyReview(a, b, id) {
  const path = record(b, id)
  const review = path + '/review'
  await confirmReview(b, false)
  await stage('cancel')
  check(
    'INT.answer.cancel',
    (await mark(b).isEnabled()) &&
      (await journal(b, id)) &&
      !b.writes.includes(review) &&
      (await dialog(b).locator('.operation-history-item').getByText('结果未知', { exact: true }).isVisible()),
    '临时设备取消核对，原记录、未决编号保持且没有核对写入',
  )
  const sequence = []
  b.page.on('request', (req) => {
    if (req.url() === path || req.url() === review) sequence.push(req.method())
  })
  const [before, response] = await Promise.all([
    b.page.waitForResponse(path),
    once(b, review, {}, () => confirmReview(b, true)),
  ])
  assert.ok(
    before.ok() &&
      same(b, await before.json(), id) &&
      sequence[0] === 'GET' &&
      response.ok() &&
      same(b, await response.json(), id, true),
  )
  await dialog(b).getByText('结果未知 · 已人工核对', { exact: true }).waitFor()
  await until(async () => !(await journal(b, id)))
  await rows(a, id, true)
  await stage('review')
  check(
    'INT.answer.review',
    b.writes.filter((url) => url === review).length === 1 &&
      !(await mark(b).count()) &&
      !a.outgoing.length &&
      b.outgoing.length === 1,
    '原号 H068 核验后 H069 仅一次，另一端刷新记录，两端保留未知并显示已人工核对',
  )
  await Promise.all([a, b].map((p) => p.activate(button(dialog(p), '关闭操作记录'))))
}

async function verifyHistory(p, first, second) {
  // Independent, read-only postcondition on each browser. It cannot satisfy
  // the earlier assertions for the product's own UI reads or lock state.
  const result = await p.page.evaluate(
    async ({ url, device }) => {
      if (new URL(url).origin !== location.origin) throw Error('unexpected origin')
      const response = await fetch(url, {
        credentials: 'same-origin',
        redirect: 'error',
        cache: 'no-store',
        headers: { 'X-RC-Device': device },
      })
      if (!response.ok) throw Error('unavailable')
      return response.json()
    },
    { url: history(p), device: p.device },
  )
  assert.ok(
    result.nextCursor === null &&
      result.items.length === 2 &&
      result.items.some((r) => same(p, r, first, true)) &&
      result.items.some((r) => same(p, r, second, false, 'confirmed')),
  )
}

async function run(a, b) {
  const both = [a, b]
  check(
    'INT.answer.scope',
    mode === 'python' &&
      a.device &&
      b.device &&
      a.device !== b.device &&
      a.target === b.target &&
      a.thread === b.thread &&
      a.epoch === b.epoch &&
      peersAgree(a.first, b.first),
    '两台临时设备共享同一隔离目标和活动会话',
  )
  await Promise.all(both.map(open))
  await stage('ready')
  await cleared(a, b)
  await stage(name)
  await Promise.all(
    both.map(async (p) => {
      p.question = await pending(p)
      p.submit = p.path + '/interactions/' + encodeURIComponent(p.question.key) + '/responses'
      await p.dock.getByText(title, { exact: true }).first().waitFor()
    }),
  )
  check(
    'INT.answer.question',
    peersAgree(a.question, b.question) && !ids.size,
    'H070 与 H091 核对同一异步题，各设备使用自己的版本',
  )

  const first = await submit(b, 'unknown')
  const id = first.operationId
  check(
    'INT.answer.unknown',
    ids.size === 1 && (await journal(b, id)),
    '首次界面提交对应一次原生拒绝，真实 H092 返回未知，保留原操作编号',
  )

  const repeated = await post(b, first)
  await stage('repeat')
  check(
    'INT.answer.repeat',
    repeated.status() === 200 && same(b, await repeated.json(), id),
    '接口复核一次同号同内容，仅返回原未知结果',
  )
  const blocked = { ...first, operationId: randomUUID() }
  const denied = await post(b, blocked)
  const rejection = await denied.json()
  await stage('conflict')
  check(
    'INT.answer.conflict',
    blocked.operationId !== id &&
      denied.status() === 409 &&
      rejection.code === 'WRITE_REJECTED' &&
      rejection.phase === 'before_dispatch' &&
      rejection.nextAction === 'correct',
    '核对前新号提交被服务拦截，未触发第二次原生调用',
  )

  await Promise.all(both.map((p) => reconnect(p, id, false)))
  await stage('reconnect')
  check(
    'INT.answer.reconnect',
    (await journal(b, id)) && !a.outgoing.length && b.outgoing.length === 1,
    '两端重连后原题、红点、原号未知回执均在，选项与输入仍锁定，无自动重放',
  )
  await Promise.all(both.map((p) => rows(p, id)))
  check(
    'INT.answer.history',
    (await mark(a).isEnabled()) && (await mark(b).isEnabled()),
    '两端会话记录中仅有同一人工交互，均显示结果未知',
  )
  await verifyReview(a, b, id)

  await Promise.all(both.map((p) => reconnect(p, id, true)))
  await stage('released')
  check(
    'INT.answer.released',
    ids.size === 1 && !a.outgoing.length && b.outgoing.length === 1,
    '核对后再次重连，原题可答，原记录仍未知且已核对，未重发',
  )
  const next = await submit(b, 'confirmed')
  check(
    'INT.answer.retry',
    ids.size === 2 && next.operationId !== blocked.operationId && next.operationId !== id,
    '明确重试使用新编号，仅多一次原生调用，H092 已确认',
  )
  await cleared(a, b)
  await Promise.all(
    both.map(async (p) => {
      await completeIndex(p, (v) => !v.items.length)
      await verifyHistory(p, id, next.operationId)
    }),
  )
  await stage('finish')
  const actions = (p) => p.writes.filter((url) => /\/(responses|review)$/.test(url))
  const expected = [b.submit, b.submit, b.submit, record(b, id) + '/review', b.submit]
  check(
    'INT.answer.finish',
    !actions(a).length &&
      !a.outgoing.length &&
      b.outgoing.length === 2 &&
      JSON.stringify(actions(b)) === JSON.stringify(expected) &&
      !(await journal(b, id)) &&
      !(await journal(b, next.operationId)),
    '双端索引和卡片退场，保留两条记录。界面两次提交，接口两次复核，一次核对写入',
  )
}

await pair(() => client(false, (a) => client(narrow, (b) => run(a, b))))
