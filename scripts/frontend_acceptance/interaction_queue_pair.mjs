import assert from 'node:assert/strict'
import { button, check, narrow, mode, pair } from './registry_fixture.mjs'
import {
  client,
  ids,
  one,
  latest,
  open,
  cleared,
  peersAgree,
  until,
  stage,
  submit,
  completeIndex,
} from './interaction_pair.mjs'

const prompt = 'Deferred prompt?'
const preview = (p) => p.page.locator('.interaction-stack-preview').filter({ hasText: prompt })
const queue = (p) => button(p.dock, '排队提交')
const strip = (p) => p.page.locator('.interaction-deferred-answer')
const cancel = (p) => button(strip(p), '取消排队')
const dismiss = (p) => button(p.dock, '关闭异步提问')
const input = (p) => p.dock.locator('.question input')
const main = (p) => p.dock.locator('.interaction-banner-main')
const keys = ['pointer', 'Enter', 'Space']
const act = (p, node, key) => (key === 'pointer' ? p.activate(node) : node.press(key))
const clean = (a, b, n = 0) =>
  ids.size === n &&
  !a.outgoing.length &&
  b.outgoing.length === n &&
  [a, b].every((p) => p.writes.filter((url) => url.endsWith('/responses')).length === p.outgoing.length)
async function view(p) {
  return until(async () => {
    const response = p.details.at(-1)
    if (response?.url() !== p.path + '/interactions') return
    const v = await response.json().catch(() => null)
    if (
      v?.targetId !== p.target ||
      v.threadId !== p.thread ||
      v.epoch !== p.epoch ||
      v.pendingUncertain ||
      !v.attached ||
      v.pending.length !== 2
    )
      return
    const [approval, q] = v.pending
    if (
      approval.key === p.first.key &&
      !approval.submitted &&
      q.method === 'agentMessage/asyncQuestion' &&
      q.blocking === false &&
      q.responseDisabled &&
      one(q.questions)?.question === prompt &&
      /^[0-9a-f]{64}$/.test(q.dismissVersion)
    )
      return q
  })
}
async function show(p) {
  await p.activate(preview(p))
  await p.activate(main(p))
  await input(p).waitFor()
  await until(() => input(p).isEnabled())
}
async function blocked(p) {
  await p.page
    .locator('.chat .transcript')
    .getByText('Synthetic queued prompt arrived', { exact: true })
    .waitFor()
  const result = await p.page.evaluate(
    async ({ url, device }) => {
      if (new URL(url).origin !== location.origin) throw Error('unexpected origin')
      const r = await fetch(url, {
        credentials: 'same-origin',
        headers: { 'X-RC-Device': device },
        cache: 'no-store',
        redirect: 'error',
      })
      if (!r.ok) throw Error('unavailable')
      return r.json()
    },
    { url: p.path + '/interactions', device: p.device },
  )
  assert.ok(
    result.targetId === p.target &&
      result.threadId === p.thread &&
      result.epoch === p.epoch &&
      result.attached &&
      !result.pendingUncertain &&
      one(result.pending)?.key === p.first.key,
  )
  assert.ok(
    (await button(p.dock, '拒绝').isEnabled()) &&
      !(await preview(p).count()) &&
      !(await queue(p).count()) &&
      !(await cancel(p).count()),
  )
}
async function useQueue(a, b) {
  const [left, right] = await Promise.all([view(a), view(b)])
  assert.ok(peersAgree(left, right))
  await show(b)
  check(
    'W18-495',
    (await queue(b).isDisabled()) &&
      (await b.dock
        .getByText('会话有待处理审批。可先填写答案，排队后将在会话可接收时发送。', { exact: true })
        .isVisible()) &&
      clean(a, b),
    '同一合成会话存在已核实审批，显示先填写再排队，尚无有效值时禁用排队',
  )
  for (const [i, key] of keys.entries()) {
    if (i) await show(b)
    const choice = b.dock.locator('.question button.option').nth(i % 2)
    await choice.focus()
    await act(b, choice, key)
    const selected = i % 2 ? 'Second' : 'First'
    check(
      'W18-' + (499 + i),
      (await input(b).inputValue()) === selected &&
        (await choice.locator('.option-indicator').innerText()) === '✓' &&
        (await queue(b).isEnabled()) &&
        !(await cancel(b).count()) &&
        clean(a, b),
      key + ' 仅选择合成 ' + selected + ' 并显示勾选，未排队或派发',
    )
    await act(b, queue(b), key)
    await cancel(b).waitFor()
    const title = strip(b).locator('[role=status]')
    check(
      'W18-' + (503 + i),
      (await button(b.dock, '拒绝').isVisible()) &&
        !(await preview(b).count()) &&
        !(await input(b).count()) &&
        clean(a, b),
      key + ' 排队后只留下阻塞审批和取消条，无原生写入',
    )
    if (!i) {
      check(
        'W18-506',
        (await title.innerText()) === '答案将在会话可接收时发送' &&
          (await title.getAttribute('title')) === 'alpha current' &&
          (await cancel(b).isEnabled()) &&
          clean(a, b),
        '等待提示明确指向当前合成会话，可取消',
      )
      const n = b.details.length
      await until(() => b.details.length > n)
      const latest = await view(b)
      await stage('queued')
      check(
        'W18-514',
        latest.contextVersion === right.contextVersion &&
          latest.responseDisabled &&
          (await cancel(b).isVisible()) &&
          clean(a, b),
        '页面新一轮 H091 仍报告同版本受阻，保留等待状态且未投递',
      )
    }
    await act(b, cancel(b), key)
    await cancel(b).waitFor({ state: 'detached' })
    await preview(b).waitFor()
    check(
      'W18-' + (509 + i),
      (await button(b.dock, '拒绝').isEnabled()) && (await preview(a).isVisible()) && clean(a, b),
      key + ' 取消等待提交后同一道问题在预览重新出现，不处理合成审批',
    )
  }
  await show(b)
  assert.equal(await input(b).inputValue(), 'First')
  await input(b).fill('queue only')
  await input(b).press('Enter')
  await cancel(b).waitFor()
  check(
    'W18-502',
    !(await input(b).count()) && (await cancel(b).isVisible()) && clean(a, b),
    '在自填框回车仅进入本页等待，审批仍阻塞，未发出响应',
  )
  await b.activate(cancel(b))
  await show(b)
  check(
    'FE7-queue-cancel-draft',
    (await input(b).inputValue()) === 'queue only' &&
      (await dismiss(b).isEnabled()) &&
      right.responseDisabled &&
      clean(a, b),
    '取消排队后同版本草稿保留，回答仍阻塞，独立的关闭版本有效',
  )
  const sent = await submit(b, { ...right, contextVersion: right.dismissVersion }, { dismiss: true }, () =>
    b.activate(dismiss(b)),
  )
  await Promise.all(
    [a, b].map(async (p) => {
      await latest(p, (r) => r.key === p.first.key && !r.submitted)
      await completeIndex(p, (index) => one(one(index.items)?.pendingKeys) === p.first.key)
      await preview(p).waitFor({ state: 'detached' })
    }),
  )
  await until(() => button(b.dock, '拒绝').isEnabled())
  check(
    'W18-484',
    sent && clean(a, b, 1) && (await button(b.dock, '拒绝').isEnabled()) && !(await cancel(b).count()),
    '仍受审批阻塞时只提交本题 dismiss=true 与关闭版本，双端保留审批，未夹带草稿或重新排队',
  )
}
async function verify(a, b, requireCurrent = false) {
  const legacyRust = mode === 'rust' && !requireCurrent
  check(
    'FE7-queue-devices',
    a.device &&
      b.device &&
      a.device !== b.device &&
      a.target === b.target &&
      a.thread === b.thread &&
      a.epoch === b.epoch &&
      peersAgree(a.first, b.first),
    '同一临时目标、代次及会话。禁止审批或提交答案，先取消所有队列再由目标撤下合成阻塞',
  )
  await Promise.all([open(a), open(b)])
  await stage('topics')
  if (legacyRust) {
    await Promise.all([blocked(a), blocked(b)])
    await stage('queued')
    check(
      'FE7-RUST-BLOCKED-queue',
      clean(a, b),
      'BLOCKED Rust 已接到合成正文，双端手工补读 H091 只有原审批，无异步问题或排队入口，零写入',
    )
  } else await useQueue(a, b)
  await stage('release')
  await cleared(a, b)
  await stage('final')
  check(
    'FE7-queue-final',
    clean(a, b, !legacyRust ? 1 : 0),
    '主动取消排队且原问题不再可提交后才撤下阻塞，未向原生会话提交任何响应',
  )
}
export { verify }
if (process.argv[1] === import.meta.filename)
  await pair(() => client(false, (a) => client(narrow, (b) => verify(a, b))))
