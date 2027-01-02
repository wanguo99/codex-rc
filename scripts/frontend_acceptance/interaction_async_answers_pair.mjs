import assert from 'node:assert/strict'
import { api, button, check, narrow, mode, pair } from './registry_fixture.mjs'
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

const panel = process.env.RC_TEST_SYNTHETIC_PANEL
assert.ok(panel === 'popup' || panel === 'inline')
const inline = panel === 'inline'
const first = inline ? 377 : 363
const area = (p) => (inline ? p.page.locator('.reader-inline-interaction') : p.dock).locator('.request-card')
const transcript = (p) =>
  p.page.locator('.chat .transcript').getByText('alpha paired message', { exact: true })
const composer = (p) => p.page.getByLabel('会话消息输入', { exact: true })
const clean = (a, b, n) =>
  ids.size === n &&
  !a.outgoing.length &&
  b.outgoing.length === n &&
  [a, b].every((p) => p.writes.filter((url) => url.endsWith('/responses')).length === p.outgoing.length)
const action = (p, el, key) => (key === 'pointer' ? p.activate(el) : el.press(key))
const keys = ['pointer', 'Enter', 'Space', 'input Enter', 'pointer', 'Enter', 'Space']
const token = /^[0-9a-f]{64}$/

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

async function blocked(p, name) {
  await p.page
    .locator('.chat .transcript')
    .getByText('Synthetic prompt ' + name, { exact: true })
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
  assert.ok(!(await p.dock.count()) && !(await area(p).count()))
}
async function answer(a, b, draft, i, key) {
  const name = 'W18-' + (first + i)
  await stage(name)
  const title = 'Prompt ' + name + '?'
  const qid = JSON.stringify(['request_user_input_async', name, 0])
  const [left, right] = await Promise.all(
    [a, b].map(async (p) => {
      const v = await latest(
        p,
        (r) => r.method === 'agentMessage/asyncQuestion' && one(r.questions)?.id === qid,
      )
      assert.equal(v.epoch, p.epoch)
      const r = one(v.pending)
      assert.ok(
        !r.submitted &&
          !r.blocking &&
          !r.responseDisabled &&
          one(r.questions).question === title &&
          token.test(r.dismissVersion) &&
          r.dismissVersion !== r.contextVersion,
      )
      await p.dot.waitFor({ state: 'attached' })
      return r
    }),
  )
  assert.ok(peersAgree(left, right))
  await a.dock.getByText(title, { exact: true }).waitFor()
  if (!inline) await b.activate(b.dock.locator('.interaction-banner-main'))
  const card = area(b).filter({ hasText: title })
  const field = card.locator('.question input')
  await until(() => field.isEnabled())
  const text = i < 3 ? (i === 1 ? 'Second' : 'First') : '  typed  ' + name + '  '
  let trigger
  if (i < 3) {
    const option = card.locator('.question button.option').nth(i === 1 ? 1 : 0)
    await option.focus()
    assert.equal(await option.getAttribute('aria-pressed'), 'true')
    assert.equal(await field.inputValue(), '')
    trigger = () => action(b, option, key)
  } else {
    await field.fill(text)
    assert.equal(await field.inputValue(), text)
    trigger = i === 3 ? () => field.press('Enter') : () => action(b, button(card, '提交答案'), key)
  }
  assert.ok(clean(a, b, i))
  const receipt = await submit(b, right, { answers: { [qid]: [text] } }, trigger)
  await stage(
    'op-' + Buffer.from(b.outgoing.at(-1).operationId.replaceAll('-', ''), 'hex').toString('base64url'),
  )
  await cleared(a, b)
  await card.waitFor({ state: 'detached' })
  await Promise.all([a, b].map((p) => completeIndex(p, (index) => !index.items.length)))
  const value = b.outgoing.at(-1).data
  check(
    name,
    receipt &&
      clean(a, b, i + 1) &&
      one(value.answers[qid]) === text &&
      Object.keys(value.answers).length === 1 &&
      (await composer(b).inputValue()) === draft,
    (inline ? '内嵌' : '浮窗') +
      ' ' +
      key +
      ' ' +
      (i < 3 ? '确认预设 ' + text : '提交保留首尾和内部空格的自填文字') +
      '。H092、合成 turn/steer 的题号、题干、值、操作号一致，原聊天草稿独立，双端索引退场',
  )
}
export async function verify(a, b, supported = mode === 'python') {
  check(
    'FE7-answers-devices',
    a.device &&
      b.device &&
      a.device !== b.device &&
      a.target === b.target &&
      a.thread === b.thread &&
      a.epoch === b.epoch &&
      peersAgree(a.first, b.first),
    '同一合成会话，两个独立设备。仅允许向隔离假目标的已存在轮次提交精确的模拟答案',
  )
  await Promise.all([open(a), open(b)])
  await stage('ready')
  await cleared(a, b)
  if (inline) await switchInline(b)
  const draft = 'ordinary independent chat draft'
  await composer(b).fill(draft)
  if (!supported) {
    const id = 'W18-' + first
    await stage(id)
    await Promise.all([a, b].map((p) => blocked(p, id)))
    await stage('checked')
    check(
      'FE7-RUST-BLOCKED-answers-' + panel,
      clean(a, b, 0) && (await composer(b).inputValue()) === draft,
      'BLOCKED Rust 只显示首个异步题的合成正文，双端同源补读 H091 没有问题，未尝试答复；其余六种手势不计验收',
    )
  } else for (const [i, key] of keys.entries()) await answer(a, b, draft, i, key)
  await stage('final')
  check(
    'FE7-answers-final',
    clean(a, b, supported ? 7 : 0),
    '未发送聊天草稿，未发起新轮次、真实操作或原生审批响应',
  )
}
if (process.argv[1] === import.meta.filename)
  await pair(() => client(false, (a) => client(narrow, (b) => verify(a, b))))
