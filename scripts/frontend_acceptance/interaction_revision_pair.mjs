// No POST is armed in this scenario. Never submit the undisclosed same-ID revision.
import assert from 'node:assert/strict'
import { isDeepStrictEqual as same } from 'node:util'
import { api, button, check, mode, narrow, pair, origin } from './registry_fixture.mjs'
import {
  client,
  ids,
  one,
  latest,
  open,
  completeIndex,
  cleared,
  peersAgree,
  until,
  stage,
} from './interaction_pair.mjs'
const note = 'Add a note?'
const cardFor = (p, title) => p.dock.locator('.request-card').filter({ hasText: title })
const preview = (p, title) => p.page.locator('.interaction-stack-preview').filter({ hasText: title })
const field = (card) => card.locator('.question input')
const confirm = (card) => button(card, '确认本题')
const finish = (card) => button(card, '提交全部答案')
const recover = (card) => button(card, '找回之前的答案')
const selected = (card) => card.locator('.question button.option[aria-pressed="true"]')
const progress = async (card, n) =>
  (await card.locator('.question-progress span').innerText()) === '已确认 ' + n + '/3 · 答完一起提交'
const clean = (peers) =>
  !ids.size && peers.every((p) => !p.outgoing.length && !p.writes.some((u) => u.endsWith('/responses')))
async function show(p, title) {
  const card = cardFor(p, title)
  if (!(await card.isVisible())) {
    const primary = p.dock.locator('.interaction-banner-copy').filter({ hasText: title })
    await primary.or(preview(p, title)).first().waitFor()
    if (await preview(p, title).isVisible()) await p.activate(preview(p, title))
    await primary.waitFor()
    await p.activate(p.dock.locator('.interaction-banner-main'))
  }
  await card.waitFor()
  return card
}
async function prepare(p, title) {
  const first = await show(p, note)
  await field(first).fill('temporary first value')
  await p.activate(confirm(first))
  const second = await show(p, title)
  await field(second).fill('temporary second value')
  await p.activate(confirm(second))
  const last = await show(p, 'Last?')
  await p.activate(last.locator('.question button.option').nth(1))
  assert.ok(
    (await progress(last, 2)) && (await finish(last).isEnabled()) && (await selected(last).count()) === 1,
  )
  return last
}
async function read(p, title) {
  const body = await latest(p, (r) => r.questions?.length === 3 && r.questions[1].question === title)
  const request = one(body.pending)
  assert.ok(body.epoch === p.epoch && request.method === 'item/tool/requestUserInput')
  return request
}
async function barrier(peers, marker) {
  await Promise.all(
    peers.map((p) =>
      p.page
        .locator('.chat .transcript')
        .getByText('alpha paired message ' + marker, { exact: true })
        .waitFor(),
    ),
  )
}
async function scope(p, key) {
  // Only observe the product's own reads. The fixture never refreshes a
  // request, index or control on behalf of the user.
  const index = await completeIndex(p, (r) => one(one(r.items)?.pendingKeys) === key)
  const response = p.reads.control.at(-1)
  assert.ok(response.ok() && !response.headers()['x-rc-stub'])
  const control = await response.json()
  const line = one(index.items)
  assert.ok(
    index.complete &&
      index.targetId === p.target &&
      index.epoch === p.epoch &&
      line?.threadId === p.thread &&
      one(line.pendingKeys) === key,
  )
  assert.ok(
    control.targetId === p.target &&
      control.epoch === p.epoch &&
      control.inputVersion &&
      control.thread?.id === p.thread &&
      one(control.thread.pendingKeys) === key,
  )
  const ws = p.streams.at(-1)
  await until(() => ws.versions?.[p.target]?.revision >= index.revision)
  const version = ws.versions[p.target]
  assert.ok(
    p.streams.length === 1 && !ws.closed && version.epoch === p.epoch && version.revision === index.revision,
  )
  return { index, control, version, detail: await latest(p), grants: await grants(p) }
}
function observe(p) {
  p.reads = { targets: [], operations: [], control: [] }
  p.page.on('request', (r) => p.currentReads?.add(r))
  p.page.on('response', (r) => {
    if (!r.ok() || r.request().method() !== 'GET') return
    if (r.url() === api + 'targets') p.reads.targets.push(r)
    if (r.url() === p.path + '/control') p.reads.control.push(r)
    if (r.url() === p.base + '/operations?' + new URLSearchParams({ threadId: p.thread }))
      p.reads.operations.push(r)
  })
}
async function grants(p) {
  const { attached, pendingUncertain, needsAttention } = await latest(p)
  const { targets, control, operations } = p.reads
  const [env, c, ops] = await Promise.all([targets, control, operations].map((rows) => rows.at(-1).json()))
  const owner = one(env.items)
  assert.ok(
    c.targetId === p.target && c.epoch === p.epoch && c.thread.id === p.thread && Array.isArray(ops.items),
  )
  return {
    attached,
    pendingUncertain,
    needsAttention,
    permitted: owner?.id === p.target && owner.manageable === true && owner.connectionState === 'online',
  }
}
async function nextDetail(p) {
  const mark = p.details.length
  await until(() => p.details.length > mark)
  return one((await latest(p)).pending)
}
async function fresh(p, title) {
  const card = await show(p, title)
  return (
    (await progress(card, 0)) &&
    (await confirm(card).isDisabled()) &&
    !(await selected(card).count()) &&
    (await field(card).inputValue()) === '' &&
    !(await recover(card).count())
  )
}
async function preflight(a, b) {
  const peers = [a, b]
  const last = await prepare(b, 'Fresh after resolution?')
  const wait = Promise.withResolvers()
  const url = b.path + '/interactions'
  let held
  const pause = async (route) => {
    const req = route.request()
    if (req.url() !== url || req.method() !== 'GET' || new URL(req.url()).origin !== origin)
      return route.abort()
    if (!held && !(await b.dock.isVisible())) {
      held = req
      await wait.promise
    }
    await route.continue()
  }
  await b.page.route(url, pause)
  try {
    // This click belongs to the separately acknowledged, fresh key only.
    // Release just the read-only preflight after both devices see retirement.
    await b.activate(finish(last))
    await until(() => held)
    await stage('cancel')
    await Promise.all(peers.map((p) => completeIndex(p, (index) => !index.items.length)))
    const response = b.page.waitForResponse((r) => r.request() === held)
    wait.resolve()
    const result = await response
    const view = await result.json()
    await cleared(a, b)
    check(
      'W18-759',
      result.ok() &&
        view.threadId === b.thread &&
        view.epoch === b.epoch &&
        !view.pending.length &&
        !view.needsAttention &&
        clean(peers),
      '仅新键用户触发提交，暂缓其只读预检至明确取消、两端完整索引清空，重读无此请求，未发出响应或重放',
    )
  } finally {
    wait.resolve()
    await b.page.unroute(url, pause)
  }
}
async function verify(a, b, requireCurrent = false) {
  const revisedQuestions = mode === 'python' || requireCurrent
  const peers = [a, b]
  assert.ok(
    a.device &&
      b.device &&
      a.device !== b.device &&
      a.epoch === b.epoch &&
      a.target === b.target &&
      a.thread === b.thread &&
      peersAgree(a.first, b.first),
  )
  peers.forEach(observe)
  await Promise.all(peers.map(open))
  await stage('ready')
  await cleared(a, b)
  await stage('original')
  const first = await Promise.all(peers.map((p) => read(p, 'Original?')))
  assert.ok(peersAgree(...first))
  const editor = await show(a, note)
  await field(editor).fill('device one')
  const input = await field(editor).elementHandle()
  const last = await prepare(b, 'Original?')
  const card = await last.elementHandle()
  const ending = await finish(last).elementHandle()
  const rights = await Promise.all(peers.map(grants))
  const counts = peers.map((p) => Object.values(p.reads).map((group) => group.length))
  await stage('identical')
  await barrier(peers, 'identical')
  const duplicate = await Promise.all(peers.map(nextDetail))
  await until(() =>
    peers.every((p, i) => Object.values(p.reads).every((group, j) => group.length > counts[i][j])),
  )
  const current = await Promise.all(peers.map(grants))
  check(
    'W18-649',
    same(rights, current) &&
      rights.every((r) => r.attached && r.permitted && !r.pendingUncertain && r.needsAttention) &&
      duplicate.every((r, i) => same(r, first[i])) &&
      (await input.evaluate((el) => el.isConnected && el.value === 'device one')) &&
      (await progress(editor, 0)) &&
      clean(peers),
    '完全相同的请求重播后，两端详情逐字段一致，首端保持原编辑输入及未确认状态',
  )
  check(
    'W18-787',
    (await card.evaluate((el) => el.isConnected)) &&
      (await ending.evaluate((el) => el.isConnected && !el.disabled)) &&
      (await progress(last, 2)) &&
      (await selected(last).count()) === 1 &&
      clean(peers),
    '第二端沿用相同的卡片和提交按钮节点，保持 2/3 本地进度与末题选择，未自动答复',
  )
  // Only require an identical event revision in the Rust observation. The Python control
  // projection may also advance when the ordered text delta arrives.
  const before = revisedQuestions ? [] : await Promise.all(peers.map((p, i) => scope(p, first[i].key)))
  await stage('changed')
  await barrier(peers, 'identical changed')
  const observed = await Promise.all(peers.map((p) => read(p, revisedQuestions ? 'Updated?' : 'Original?')))
  if (revisedQuestions) {
    assert.ok(peersAgree(...observed))
    check(
      'W18-734',
      observed.every((r, i) => r.key === first[i].key && r.contextVersion !== first[i].contextVersion) &&
        (await fresh(b, 'Updated?')) &&
        (await fresh(b, 'Last?')) &&
        clean(peers),
      '无先行取消的同原生号修订，两端公开请求键未变但答复版本已变，受影响文本与末题决定清空，需重新逐题确认',
    )
  } else {
    for (let i = 0; i < 2; i++) {
      // Each pass requires new GETs *started* after the ordered marker,
      // including the complete index, device permissions and operations.
      for (const p of peers) p.currentReads = new WeakSet()
      await until(() =>
        peers.every((p) =>
          [p.indices, p.details, ...Object.values(p.reads)].every((group) =>
            p.currentReads.has(group.at(-1)?.request()),
          ),
        ),
      )
      const after = await Promise.all(peers.map(async (p) => one((await latest(p)).pending)))
      const states = await Promise.all(peers.map((p, i) => scope(p, after[i].key)))
      assert.ok(states.every((v, j) => same(v, before[j])) && after.every((r, j) => same(r, first[j])))
    }
    check(
      'FE7.Rust.revision.blocked',
      (await input.evaluate((el) => el.isConnected && el.value === 'device one')) &&
        (await ending.evaluate((el) => el.isConnected && !el.disabled)) &&
        (await progress(last, 2)) &&
        (await selected(last).count()) === 1 &&
        clean(peers),
      'BLOCKED 原生题干修订后两端均见后续文本。各两轮应用自发 H045/067/070/086/091 后旧题、控制、权限、索引和事件版本未变，旧确认可用。未提交旧题',
    )
  }
  await stage('reuse')
  await barrier(peers, 'identical changed reused')
  const renewed = await Promise.all(peers.map((p) => read(p, 'Fresh after resolution?')))
  await Promise.all(
    peers.map((p, i) => completeIndex(p, (index) => one(one(index.items)?.pendingKeys) === renewed[i].key)),
  )
  check(
    'W18-648',
    peersAgree(...renewed) &&
      renewed.every((r, i) => r.key !== first[i].key && r.contextVersion !== first[i].contextVersion) &&
      (await fresh(a, note)) &&
      (await fresh(b, note)) &&
      (await fresh(b, 'Fresh after resolution?')) &&
      !(await ending.evaluate((el) => el.isConnected)) &&
      clean(peers),
    '显式结束后立即重用相同原生号，新题在完整索引中使用新键，双端新草稿没有旧选择、确认或恢复文本',
  )
  await preflight(a, b)
  await stage('final')
}
export { verify }
if (process.argv[1] === import.meta.filename)
  await pair(() => client(false, (a) => client(narrow, (b) => verify(a, b))))
