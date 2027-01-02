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

const question = (phase) => 'Prompt ' + phase + '?'
const qid = JSON.stringify(['request_user_input_async', 'stable-async-question', 0])
const main = (p) => p.dock.locator('.interaction-banner-main')
const close = (p) => button(p.dock, '关闭异步提问')
const clean = (a, b, n) =>
  ids.size === n &&
  !a.outgoing.length &&
  b.outgoing.length === n &&
  [a, b].every((p) => p.writes.filter((url) => url.endsWith('/responses')).length === p.outgoing.length) &&
  b.outgoing.every(({ data }) => data.dismiss === true && Object.keys(data).length === 1)
const path = (p, r) => p.path + '/interactions/' + encodeURIComponent(r.key) + '/responses'
const version = (r) => ({ ...r, contextVersion: r.dismissVersion })
const dismiss = (p, r, act = () => p.activate(close(p))) => submit(p, version(r), { dismiss: true }, act)
const empty = (p) => completeIndex(p, (index) => !index.items.length)
async function observed(p, phase) {
  const view = await latest(p, (r) => one(r.questions)?.question === question(phase))
  assert.equal(view.epoch, p.epoch)
  const r = one(view.pending)
  assert.ok(
    r.method === 'agentMessage/asyncQuestion' &&
      !r.blocking &&
      r.responseDisabled &&
      !r.contextVersion &&
      /^[0-9a-f]{64}$/.test(r.dismissVersion) &&
      one(r.questions)?.id === qid,
  )
  await p.dock.getByText(question(phase), { exact: true }).waitFor()
  await until(() => close(p).isEnabled())
  return r
}
async function same(a, b, phase, prior) {
  const rows = await Promise.all([observed(a, phase), observed(b, phase)])
  assert.equal(rows[0].key, rows[1].key)
  if (prior)
    for (const [i, item] of rows.entries()) {
      assert.ok(item.key === prior[i].key && item.dismissVersion !== prior[i].dismissVersion)
    }
  return rows
}
async function blocked(a, b) {
  for (const phase of ['original', 'revised', 'restored', 'latest']) {
    await stage(phase)
    await Promise.all(
      [a, b].map(async (p) => {
        await p.page
          .locator('.chat .transcript')
          .getByText('Synthetic item ' + phase, { exact: true })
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
            !result.pending.length,
        )
        await p.dot.waitFor({ state: 'detached' })
        assert.ok(!(await p.dock.count()) && !(await close(p).count()))
      }),
    )
  }
  check(
    'FE7-RUST-BLOCKED-dismissal',
    clean(a, b, 0),
    'BLOCKED Rust 展示了同号合成正文的四个修订，但双端同源补读 H091 无异步问题，没有关闭入口或写入',
  )
}

// Never fabricate a response. Delay the actual request once, or delay only its
// consumption by this page. No URL, method, credential, or payload is changed.
async function barrier(peer, r, before) {
  await peer.page.evaluate(
    ({ url, before }) => {
      const original = window.fetch
      let release
      const wait = new Promise((resolve) => {
        release = resolve
      })
      const state = {
        held: false,
        done: false,
        release: () => {
          window.fetch = original
          release()
        },
      }
      window.dismissalBarrier = state
      window.fetch = async (...args) => {
        const [path, opts] = args
        if (
          typeof path !== 'string' ||
          new URL(path, location.origin).href !== url ||
          opts?.method !== 'POST'
        )
          return original(...args)
        if (state.held) throw Error('duplicate synthetic dismissal')
        const result = before ? null : await original(...args)
        // Drain a clone so Chromium can expose the complete HTTP response to
        // Playwright. The application still receives its original body untouched.
        if (result) await result.clone().arrayBuffer()
        state.held = true
        await wait
        state.done = true
        return before ? original(...args) : result
      }
    },
    { url: path(peer, r), before },
  )
}
const held = (peer) => until(() => peer.page.evaluate(() => window.dismissalBarrier.held))
const release = (peer) => peer.page.evaluate(() => window.dismissalBarrier.release())
async function stale(a, b, original) {
  const old = original[1]
  await barrier(b, old, true)
  const [response, accepted] = await Promise.all([
    b.page.waitForResponse(path(b, old)),
    dismiss(b, old, async () => {
      try {
        await b.activate(close(b))
        await held(b)
        await b.dock.waitFor({ state: 'detached' })
        check(
          'W18-627',
          clean(a, b, 0) && (await close(a).isEnabled()),
          '已明确关闭本题，暂停派发时只隐藏本页卡片，另一设备仍可见，尚无 HTTP 写入',
        )
        await stage('revised')
        const left = await observed(a, 'revised')
        assert.ok(left.key === original[0].key && left.dismissVersion !== original[0].dismissVersion)
      } finally {
        await release(b)
      }
    }),
  ])
  const error = await response.json()
  check(
    'W18-492',
    !accepted &&
      response.status() === 409 &&
      error.code === 'INTERACTION_CHANGED' &&
      error.phase === 'before_dispatch' &&
      error.nextAction === 'correct' &&
      clean(a, b, 1),
    '点击后在真正派发前修订，旧关闭请求被 H092 明确拒绝，409 发生在上游派发前，未夹带答案',
  )
  const rows = await same(a, b, 'revised', original)
  const notice = b.dock.getByText('本次操作未发送，请按最新内容操作。', { exact: true })
  await notice.waitFor()
  check(
    'W18-767',
    (await notice.getAttribute('role')) === 'status' && (await close(b).isEnabled()) && clean(a, b, 1),
    '旧请求明确未派发后解除锁，出现核对新内容的状态提示且没有代理重试',
  )
  const sent = await dismiss(b, rows[1])
  await cleared(a, b)
  await Promise.all([empty(a), empty(b)])
  check('W18-493', sent && clean(a, b, 2), '重读修订后仅在用户再次点击时提交新的关闭版本，双端完整索引均退场')
  return rows
}
async function late(a, b, prior) {
  await stage('restored')
  const indexes = await Promise.all(
    [a, b].map((p, i) =>
      completeIndex(
        p,
        (v) => one(v.items)?.threadId === p.thread && one(one(v.items).pendingKeys) === prior[i].key,
      ),
    ),
  )
  check(
    'FE7-dismissal-return',
    indexes.length === 2 && clean(a, b, 2),
    '两端完整索引确定先退场，随后同一会话同键再次入场，尚未人工打开或派发',
  )
  const rows = await same(a, b, 'restored', prior).catch(() => null)
  check(
    'W18-490',
    !!rows && (await close(a).isEnabled()) && (await close(b).isEnabled()) && clean(a, b, 2),
    '明确关闭后同题号的新内容重新出现，双端按各自的新关闭版本操作',
  )
  await barrier(b, rows[1], false)
  try {
    const ok = await dismiss(b, rows[1])
    await held(b)
    assert.ok(ok && clean(a, b, 3))
    await stage('latest')
    const left = await observed(a, 'latest')
    check(
      'W18-630',
      left.key === rows[0].key && left.dismissVersion !== rows[0].dismissVersion && clean(a, b, 3),
      '上一关闭服务端已确认，本页尚未消费回执，另一端看到同号更新且关闭版本不同',
    )
  } finally {
    await release(b)
  }
  const fresh = await same(a, b, 'latest', rows)
  check(
    'W18-491',
    (await b.page.evaluate(() => window.dismissalBarrier.done)) &&
      (await close(b).isEnabled()) &&
      clean(a, b, 3),
    '迟到的旧关闭回执不隐藏同键新题，重新核对后保留可用关闭入口',
  )
  const ok = await dismiss(b, fresh[1])
  await cleared(a, b)
  await Promise.all([empty(a), empty(b)])
  check(
    'W18-776',
    ok && clean(a, b, 4),
    '显式关闭新修订只使用最新关闭版本，旧回执没有阻塞新修订，两端完整索引均退场',
  )
}
async function verify(a, b, requireCurrent = false) {
  const legacyRust = mode === 'rust' && !requireCurrent
  check(
    'FE7-dismissal-devices',
    a.device &&
      b.device &&
      a.device !== b.device &&
      a.target === b.target &&
      a.thread === b.thread &&
      a.epoch === b.epoch &&
      peersAgree(a.first, b.first),
    '同一临时目标和会话，双设备只允许独立关闭，不允许原生回复',
  )
  await Promise.all([open(a), open(b)])
  await stage('ready')
  await cleared(a, b)
  if (legacyRust) await blocked(a, b)
  else {
    await stage('original')
    const original = await same(a, b, 'original')
    await b.activate(main(b))
    await b.dock.locator('.question input').waitFor()
    check(
      'W18-483',
      !original[1].contextVersion &&
        (await close(b).isEnabled()) &&
        (await b.dock.getByText('当前暂不能作答。', { exact: true }).isVisible()) &&
        clean(a, b, 0),
      '仅有关闭版本，答复版本缺失，详情禁用回答但独立关闭仍可用',
    )
    check(
      'W18-496',
      (await b.dock.locator('.question input').isDisabled()) &&
        !(await button(b.dock, '排队提交').count()) &&
        (await b.dock
          .getByText('当前会话暂不接受答案，请先处理阻塞交互或等待恢复。', { exact: true })
          .isVisible()) &&
        clean(a, b, 0),
      '仅有暂不能回答的异步题，未发现对应的阻塞待办，不提供排队入口',
    )
    await b.activate(button(b.dock, '收起交互面板'))
    await late(a, b, await stale(a, b, original))
  }
  await stage('final')
  check('FE7-dismissal-final', clean(a, b, !legacyRust ? 4 : 0), '未产生任何原生响应、直接消息或额外请求')
}
export { same, blocked, clean, dismiss, close, question, verify }
if (process.argv[1] === import.meta.filename)
  await pair(() => client(false, (a) => client(narrow, (b) => verify(a, b))))
