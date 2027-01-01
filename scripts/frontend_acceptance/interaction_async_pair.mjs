import assert from 'node:assert/strict'
import { api, narrow, mode, button, pair, check } from './registry_fixture.mjs'
import {
  client,
  ids,
  one,
  open,
  cleared,
  peersAgree,
  until,
  stage,
  submit,
  completeIndex,
} from './interaction_pair.mjs'
import { nextLabel } from './async_question_label.mjs'
const count = 14
const question = (i) => 'Async prompt ' + i + '?'
const title = (r) => one(r.questions)?.question
const preview = (p) => p.page.locator('.interaction-stack-preview')
const main = (p) => p.dock.locator('.interaction-banner-main')
const label = (p) => p.dock.locator('.interaction-banner-copy small')
const area = (p) => p.dock.locator('.request-card')
const field = (card) => card.locator('.question input')
const inline = (p) => p.page.locator('.reader-inline-interaction .request-card')
const dismiss = (where) => button(where, '关闭异步提问')
const collapse = (where) => button(where, '收起异步提问')
const active = (el) => el.evaluate((node) => document.activeElement === node)
const valid = (token) => /^[0-9a-f]{64}$/.test(token)
const clean = (a, b, n) =>
  ids.size === n &&
  !a.outgoing.length &&
  b.outgoing.length === n &&
  [a, b].every((p) => p.writes.filter((url) => url.endsWith('/responses')).length === p.outgoing.length)
const keys = ['pointer', 'Enter', 'Space']
const use = (p, el, key) => (key === 'pointer' ? p.activate(el) : el.press(key))
const w = (id) => 'W18-' + id
async function all(peer, n) {
  return until(async () => {
    const response = peer.details.at(-1)
    if (response?.url() !== peer.path + '/interactions') return
    const v = await response.json().catch(() => null)
    if (
      v?.attached &&
      !v.pendingUncertain &&
      v.targetId === peer.target &&
      v.threadId === peer.thread &&
      v.epoch === peer.epoch &&
      v.pending.length === n
    )
      return v.pending
  })
}
async function blocked(a, b) {
  for (const p of [a, b]) {
    await p.page.locator('.chat .transcript').getByText('Synthetic topics arrived', { exact: true }).waitFor()
    const [index, view] = await p.page.evaluate(
      async ({ urls, device }) =>
        Promise.all(
          urls.map(async (url) => {
            if (new URL(url).origin !== location.origin) throw Error('unexpected scope')
            const response = await fetch(url, {
              credentials: 'same-origin',
              headers: { 'X-RC-Device': device },
              redirect: 'error',
              cache: 'no-store',
            })
            if (!response.ok) throw Error('inspection unavailable')
            return response.json()
          }),
        ),
      { urls: [p.base + '/pending', p.path + '/interactions'], device: p.device },
    )
    assert.ok(index.complete && index.targetId === p.target && index.epoch === p.epoch && !index.items.length)
    assert.ok(
      view.targetId === p.target &&
        view.threadId === p.thread &&
        view.epoch === p.epoch &&
        view.attached &&
        !view.pendingUncertain &&
        !view.pending.length,
    )
    await p.dot.waitFor({ state: 'detached' })
    assert.ok(!(await p.dot.count()) && !(await p.dock.count()) && !(await dismiss(p.page).count()))
  }
  check(
    'FE7-RUST-BLOCKED-async',
    clean(a, b, 0),
    'BLOCKED Rust 已显示合成异步消息，双端同源补读索引和 H091 均无问题，不出现关闭或答复入口。未向上游发出任何响应',
  )
}
async function pairViews(a, b, n) {
  const [left, right] = await Promise.all([all(a, n), all(b, n)])
  assert.ok(
    right.every(
      (r, i) =>
        peersAgree(left[i], r) &&
        r.method === 'agentMessage/asyncQuestion' &&
        !r.submitted &&
        r.blocking === false &&
        title(left[i]) === title(r) &&
        title(r) === question(count - n + i + 1) &&
        valid(r.dismissVersion) &&
        r.dismissVersion !== r.contextVersion,
    ),
  )
  return right
}
async function focus(a, b) {
  const req = await pairViews(a, b, count)
  await preview(b).first().waitFor()
  check(
    'FE7-async-display',
    (await label(b).innerText()) === title(req[0]) &&
      (await preview(b).first().locator('strong').innerText()) === title(req[1]) &&
      (await dismiss(b.dock).isEnabled()) &&
      clean(a, b, 0),
    '原生 async 题目按序到达两个设备，逐题有独立答复和关闭版本',
  )
  await b.activate(preview(b).first())
  await until(() => active(b.dock))
  assert.equal(await label(b).innerText(), title(req[1]))
  await b.page.keyboard.press('Escape')
  await until(async () => (await label(b).innerText()) === title(req[0]) && (await active(b.dock)))
  await b.page.keyboard.press('Escape')
  await until(async () => (await label(b).innerText()) === title(req[2]) && (await active(b.dock)))
  check(
    'W18-564',
    (await label(a).innerText()) === title(req[0]) &&
      (await a.dot.count()) === 1 &&
      (await b.dot.count()) === 1 &&
      clean(a, b, 0),
    '修复验收。切至第二道异步题后连续 Escape，焦点依次交给第一、第三道，无需补焦，另端未隐藏',
  )
  await b.activate(button(b.page, '查看待处理交互'))
  await until(async () => (await label(b).innerText()) === title(req[0]) && (await active(main(b))))
}
async function switchInline(p) {
  const ok = await p.page.evaluate(() => {
    const keys = Object.keys(localStorage).filter((key) =>
      key.startsWith('codex-rc.workspace.appearance.v1:'),
    )
    if (keys.length !== 1) return false
    const [key] = keys
    localStorage.setItem(
      key,
      JSON.stringify({ ...JSON.parse(localStorage.getItem(key)), autoInteractionPopup: false }),
    )
    return true
  })
  assert.ok(ok)
  const last = p.streams.at(-1)
  const session = p.page.waitForResponse(api + 'auth/session')
  await p.page.reload()
  assert.equal((await (await session).json()).deviceId, p.device)
  await transcript(p).waitFor()
  await until(
    () =>
      p.streams.at(-1) !== last &&
      p.streams.at(-1)?.versions?.[p.target]?.epoch === p.epoch &&
      p.streams.at(-1).selected?.threadId === p.thread,
  )
}
async function reopenInline(p) {
  const before = p.details.length
  if (narrow) await p.activate(button(p.page, '返回会话列表'))
  await p.activate(badge(p))
  await inline(p).first().waitFor()
  await until(() => p.details.length > before)
  assert.equal(await p.dock.count(), 0)
}

const transcript = (p) =>
  p.page.locator('.chat .transcript').getByText('alpha paired message', { exact: true })
const badge = (p) => p.row.locator('.quick-key')
const inlinePanel = '内嵌'
const compactPanel = '紧凑'
const expandedPanel = '展开'
let total = 0
const current = (p) => p.dock.locator('.interaction-banner-copy small')
const cardFor = (p, panel) => (panel === inlinePanel ? inline(p).first() : area(p))
async function locate(b, panel, q) {
  if (panel === inlinePanel) {
    const node = inline(b).first()
    await node.filter({ hasText: q }).waitFor()
    return node
  }
  await current(b).filter({ hasText: q }).waitFor()
  if (panel === expandedPanel) {
    await b.activate(main(b))
    await area(b).filter({ hasText: q }).waitFor()
  }
  return b.dock
}
async function collapsePanel(p) {
  await p.activate(button(p.dock, '收起交互面板'))
  await main(p).waitFor()
}
async function typeDraft(p, panel, q, text) {
  const popup = panel !== inlinePanel
  const target = popup ? expandedPanel : panel
  await locate(p, target, q)
  const input = field(cardFor(p, target))
  await until(() => input.isEnabled())
  await input.fill(text)
  if (popup) await collapsePanel(p)
}
async function localOnly(a, b, panel, offset) {
  const [r, other] = await pairViews(a, b, count - total)
  for (const [i, key] of keys.entries()) {
    const q = title(r),
      text = 'local input ' + offset + ' ' + i
    await typeDraft(b, panel, q, text)
    const node = await locate(b, panel, q)
    await use(b, collapse(node), key)
    if (panel === inlinePanel) {
      await inline(b)
        .first()
        .filter({ hasText: title(other) })
        .waitFor()
      assert.equal(await inline(b).filter({ hasText: q }).count(), 0)
      await reopenInline(b)
    } else {
      await label(b)
        .filter({ hasText: title(other) })
        .waitFor()
      await b.activate(button(b.page, '查看待处理交互'))
    }
    const target = panel === inlinePanel ? panel : expandedPanel
    await locate(b, target, q)
    const input = field(cardFor(b, target))
    check(
      w(offset + i),
      (await input.inputValue()) === text &&
        (await label(a).innerText()) === q &&
        (await a.dot.count()) === 1 &&
        (await b.dot.count()) === 1 &&
        clean(a, b, total),
      panel + ' ' + key + ' 仅在本页收起当前异步题，另一题保留，重新打开后恢复未提交输入和双端提示',
    )
    if (target !== inlinePanel) await collapsePanel(b)
  }
}
async function suppress(a, b, panel, offset) {
  const [r] = await pairViews(a, b, count - total)
  const root = await locate(b, panel, title(r))
  const el = dismiss(root)
  await until(() => el.isEnabled())
  for (const [i, field] of ['repeat', 'isComposing'].entries()) {
    const suppressed = await el.evaluate((node, field) => {
      const event = new KeyboardEvent('keydown', {
        key: 'Enter',
        bubbles: true,
        cancelable: true,
        [field]: true,
      })
      return event[field] && !node.dispatchEvent(event)
    }, field)
    check(
      w(offset + i),
      suppressed && (await el.isEnabled()) && clean(a, b, total),
      panel + ' 异步题关闭按钮抑制 ' + field + ' Enter 的默认动作，未提交关闭',
    )
  }
  await el.dispatchEvent('click', { detail: 2 })
  assert.equal((await pairViews(a, b, count - total))[0].key, r.key)
  check(
    w(offset + 2),
    (await el.isEnabled()) && clean(a, b, total),
    panel + ' 异步题关闭按钮忽略连击落到当前题的第二次 click，未提交关闭',
  )
  if (panel === expandedPanel) await collapsePanel(b)
}
async function remove(a, b, panel, offset) {
  for (const [i, key] of keys.entries()) {
    const [r, next] = await pairViews(a, b, count - total)
    const text = 'unsent input ' + offset + ' ' + i
    await typeDraft(b, panel, title(r), text)
    const node = await locate(b, panel, title(r))
    const el = dismiss(node)
    await until(() => el.isEnabled())
    const ok = await submit(b, { ...r, contextVersion: r.dismissVersion }, { dismiss: true }, () =>
      use(b, el, key),
    )
    total++
    const rows = await pairViews(a, b, count - total)
    await Promise.all(
      [a, b].map((p) =>
        completeIndex(p, (v) => {
          const item = one(v.items)
          return (
            item?.threadId === p.thread &&
            item.pendingKeys.length === rows.length &&
            !item.pendingKeys.includes(r.key) &&
            rows.every((row) => item.pendingKeys.includes(row.key))
          )
        }),
      ),
    )
    const cleanPayload = b.outgoing.at(-1).data
    const latestIsNext = rows[0].key === next.key && (await nextLabel(label(a), title(next))) === title(next)
    const noMessage = await Promise.all(
      [a, b].map((p) => p.page.locator('.chat .transcript').getByText(text, { exact: true }).count()),
    )
    check(
      w(offset + (i === 0 && narrow ? 3 : i)),
      ok &&
        latestIsNext &&
        cleanPayload.dismiss === true &&
        Object.keys(cleanPayload).length === 1 &&
        noMessage.every((n) => !n) &&
        clean(a, b, total),
      panel +
        ' ' +
        (i === 0 && narrow ? 'tap' : key) +
        ' 独立关闭异步题，只用 dismissVersion 和 dismiss=true。两端新索引只移除本题，未发送填写的答案或生成原生消息',
    )
  }
}
async function closeQuestions(a, b) {
  for (const [panel, offset] of [
    [compactPanel, 433],
    [expandedPanel, 450],
    [inlinePanel, 467],
  ]) {
    if (panel === inlinePanel) await switchInline(b)
    await localOnly(a, b, panel, offset)
    await remove(a, b, panel, offset + 3)
    await suppress(a, b, panel, offset + 7)
  }
  check(
    'FE7-async-final',
    total === 9 && clean(a, b, 9),
    '九次明确关闭对应九个操作号，每次仅移除一个问题，其他问题留在隔离会话内',
  )
}

export async function verify(a, b, supported = mode === 'python') {
  check(
    'FE7-async-devices',
    a.device &&
      b.device &&
      a.device !== b.device &&
      a.target === b.target &&
      a.thread === b.thread &&
      a.epoch === b.epoch &&
      peersAgree(a.first, b.first),
    '两个独立设备和同一临时会话。只允许逐题关闭，禁止任何原生回复',
  )
  await Promise.all([open(a), open(b)])
  await stage('ready')
  await cleared(a, b)
  await stage('topics')
  if (!supported) await blocked(a, b)
  else {
    await focus(a, b)
    await closeQuestions(a, b)
  }
  await stage('final')
}
if (process.argv[1] === import.meta.filename)
  await pair(() => client(false, (a) => client(narrow, (b) => verify(a, b))))
