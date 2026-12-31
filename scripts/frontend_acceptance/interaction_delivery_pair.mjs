import assert from 'node:assert/strict'
import { isDeepStrictEqual as same } from 'node:util'
import { button, check, mode, narrow, pair } from './registry_fixture.mjs'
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
  submit,
} from './interaction_pair.mjs'
const prompts = ['Original queue?', 'Updated queue?', 'Prompt delivery?']
const qid = (i) => JSON.stringify(['request_user_input_async', i === 2 ? 'delivery' : 'queued-revision', 0])
const preview = (p, i) => p.page.locator('.interaction-stack-preview').filter({ hasText: prompts[i] })
const field = (p) => p.dock.locator('.question input')
const queue = (p) => button(p.dock, '排队提交')
const cancel = (p) => button(p.page.locator('.interaction-deferred-answer'), '取消排队')
const dismiss = (p) => button(p.dock, '关闭异步提问')
const count = (a, b, x, y) =>
  ids.size === x + y &&
  a.outgoing.length === x &&
  b.outgoing.length === y &&
  [a, b].every((p) => p.writes.filter((u) => u.endsWith('/responses')).length === p.outgoing.length)
async function view(p, i) {
  return until(async () => {
    const r = p.details.at(-1)
    if (r?.url() !== p.path + '/interactions') return
    const v = await r.json().catch(() => null)
    if (
      !v ||
      v.targetId !== p.target ||
      v.threadId !== p.thread ||
      v.epoch !== p.epoch ||
      !v.attached ||
      v.pendingUncertain ||
      !v.needsAttention ||
      v.pending?.length !== 2
    )
      return
    const [approval, q] = v.pending
    const question = one(q.questions)
    if (
      approval.key === p.first.key &&
      !approval.submitted &&
      q.method === 'agentMessage/asyncQuestion' &&
      q.blocking === false &&
      q.responseDisabled &&
      question?.question === prompts[i] &&
      question.id === qid(i) &&
      /^[0-9a-f]{64}$/.test(q.dismissVersion) &&
      q.contextVersion !== q.dismissVersion
    )
      return q
  })
}
async function show(p, i) {
  if (await field(p).isVisible()) return
  const banner = p.dock.locator('.interaction-banner-copy').filter({ hasText: prompts[i] })
  await banner.or(preview(p, i)).first().waitFor()
  if (await preview(p, i).isVisible()) await p.activate(preview(p, i))
  await banner.waitFor()
  await p.activate(p.dock.locator('.interaction-banner-main'))
  await field(p).waitFor()
  await until(() => field(p).isEnabled())
}
async function enqueue(p, i, text) {
  await show(p, i)
  assert.equal(await field(p).inputValue(), '')
  await field(p).fill(text)
  await p.activate(queue(p))
  await cancel(p).waitFor()
  assert.ok(!(await field(p).count()) && (await cancel(p).isEnabled()))
}
async function absent(p) {
  await p.page.locator('.chat .transcript').getByText('Synthetic queued topics', { exact: true }).waitFor()
  const mark = p.details.length
  await until(() => p.details.length > mark)
  const v = await latest(p, (r) => r.key === p.first.key)
  return (
    v.epoch === p.epoch &&
    !(await preview(p, 0).count()) &&
    !(await queue(p).count()) &&
    !(await cancel(p).count()) &&
    (await button(p.dock, '拒绝').isEnabled())
  )
}
async function revision(a, b) {
  const prior = await Promise.all([a, b].map((p) => view(p, 0)))
  assert.ok(peersAgree(...prior))
  await enqueue(b, 0, 'do not deliver this value')
  const previous = b.details.length
  await until(() => b.details.length > previous)
  const blocked = await view(b, 0)
  check(
    'W18-512',
    same(blocked, prior[1]) &&
      blocked.responseDisabled &&
      (await cancel(b).isVisible()) &&
      !(await cancel(a).count()) &&
      count(a, b, 0, 0),
    '新一轮详情核对同一会话和题目原版本，审批仍未结束，排队仅在第二设备保留，未投递',
  )
  const started = performance.now()
  const elapsed = () => Math.round(performance.now() - started)
  await stage('changed')
  const fresh = await Promise.all([a, b].map((p) => view(p, 1)))
  check(
    'INT-009.revision',
    peersAgree(...fresh) &&
      fresh.every((q, i) => q.key === prior[i].key && q.contextVersion !== prior[i].contextVersion),
    '两端同键新修订均可读，距触发更题 ' + elapsed() + ' ms',
  )
  await cancel(b).waitFor({ state: 'detached' })
  check(
    'INT-009.retired',
    count(a, b, 0, 0) && !(await cancel(a).count()),
    '旧排队条已撤下，两端都未发答复，距触发更题 ' + elapsed() + ' ms',
  )
  await show(b, 1)
  const notice = b.dock.getByText('排队答案未发送，请按最新内容作答。', { exact: true }).first()
  await notice.waitFor()
  check(
    'W18-518',
    (await field(b).inputValue()) === '' &&
      (await field(b).isEnabled()) &&
      (await queue(b).isDisabled()) &&
      count(a, b, 0, 0),
    '第二端显示重新作答提示，输入框可用且无旧值，未代答。距触发更题 ' + elapsed() + ' ms',
  )
  await enqueue(b, 1, 'cancelled through the first device')
  await show(a, 1)
  const closed = await submit(
    a,
    { ...fresh[0], contextVersion: fresh[0].dismissVersion },
    { dismiss: true },
    () => a.activate(dismiss(a)),
  )
  await Promise.all(
    [a, b].map(async (p) => {
      await latest(p, (r) => r.key === p.first.key && !r.submitted)
      await completeIndex(p, (index) => one(one(index.items)?.pendingKeys) === p.first.key)
    }),
  )
  await cancel(b).waitFor({ state: 'detached' })
  await stage('retired')
  await until(() => button(b.dock, '拒绝').isEnabled())
  await preview(b, 1).waitFor({ state: 'detached' })
  check(
    'W18-520',
    closed &&
      count(a, b, 1, 0) &&
      a.outgoing[0].data.dismiss === true &&
      !(await preview(b, 1).count()) &&
      (await button(b.dock, '拒绝').isEnabled()),
    '另一端明确只关闭修订后的异步题，完整索引仅余原审批，第二端排队条与旧预览消失，未代答或处置审批',
  )
}
async function delivery(a, b) {
  await stage('delivery')
  const [left, right] = await Promise.all([a, b].map((p) => view(p, 2)))
  const text = '  typed  delivery  '
  assert.ok(peersAgree(left, right))
  await enqueue(b, 2, text)
  await stage('blocked')
  const previous = b.details.length
  const result = await submit(b, right, { answers: { [qid(2)]: [text] } }, () => stage('release'))
  const outgoing = one(b.outgoing)
  assert.ok(outgoing)
  await stage('op-' + Buffer.from(outgoing.operationId.replaceAll('-', ''), 'hex').toString('base64url'))
  await cleared(a, b)
  await cancel(b).waitFor({ state: 'detached' })
  await Promise.all([a, b].map((p) => completeIndex(p, (index) => !index.items.length)))
  const after = await Promise.all(b.details.slice(previous).map((r) => r.json().catch(() => null)))
  const eligible = after.filter(
    (v) =>
      v?.targetId === b.target &&
      v.threadId === b.thread &&
      v.epoch === b.epoch &&
      one(v.pending)?.key === right.key &&
      !one(v.pending).responseDisabled &&
      one(v.pending).contextVersion === right.contextVersion,
  )
  check(
    'W18-515',
    result &&
      eligible.length >= 2 &&
      eligible.every((v) => same(one(v.pending).questions, right.questions)) &&
      count(a, b, 1, 1) &&
      outgoing.data.answers[qid(2)][0] === text,
    '合成端撤销审批后，正常核对与再次提交预检均只剩未改版的原题，保留首尾空格的明确排队答案只交付一次，回执操作号与隔离原生帧严格相同',
  )
}
async function verify(a, b, requireCurrent = false) {
  const legacyRust = mode === 'rust' && !requireCurrent
  assert.ok(
    a.device &&
      b.device &&
      a.device !== b.device &&
      a.target === b.target &&
      a.thread === b.thread &&
      a.epoch === b.epoch &&
      peersAgree(a.first, b.first),
  )
  await Promise.all([a, b].map(open))
  await stage('topics')
  if (legacyRust) {
    const rows = await Promise.all([a, b].map(absent))
    await stage('unavailable')
    await cleared(a, b)
    check(
      'FE7.Rust.delivery.blocked',
      rows.every(Boolean) && count(a, b, 0, 0),
      'BLOCKED Rust 同步正文后双端真实重读仍仅有审批，无独立异步题或排队控件。撤销合成审批，零响应',
    )
  } else {
    await revision(a, b)
    await delivery(a, b)
  }
  await stage('final')
}
export { verify }
if (process.argv[1] === import.meta.filename)
  await pair(() => client(false, (a) => client(narrow, (b) => verify(a, b))))
