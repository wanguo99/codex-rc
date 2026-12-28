// Never arm H092. Reuse of the synthetic key is allowed only after a real
// complete empty index, with no in-flight, unresolved or submitted response.
import assert from 'node:assert/strict'
import { api, button, mode, narrow, pair, check } from './registry_fixture.mjs'
import { client, ids, one, latest, completeIndex, stage, open, until } from './interaction_pair.mjs'

const draft = ' Keep this private synthetic draft  '
const intact = (p) =>
  !ids.size && !p.armed && !p.outgoing.length && !p.writes.some((u) => u.endsWith('/responses'))
const version = (p) => p.streams.at(-1)?.versions?.[p.target]?.revision
const item = (p) => one(p.items)
const matches = (p, key, index) =>
  index.targetId === p.target &&
  index.epoch === p.epoch &&
  index.complete &&
  item(index)?.threadId === p.thread &&
  one(item(index)?.pendingKeys) === key
async function marker(p, name) {
  const before = version(p)
  await stage(name)
  return until(() => version(p) > before && version(p))
}
async function clear(p, name) {
  const revision = await marker(p, name)
  await completeIndex(p, (i) => i.revision >= revision && !i.items.length)
  await p.dock.waitFor({ state: 'detached' })
  await p.dot.waitFor({ state: 'detached' })
  assert.ok(intact(p))
}
async function load(p, name) {
  const count = p.details.length
  const revision = await marker(p, name)
  await completeIndex(p, (i) => i.revision >= revision && i.items.length === 1)
  await until(() => p.details.length > count)
  const question = one((await latest(p, (r) => r.method === 'item/tool/requestUserInput')).pending)
  assert.ok(question.contextVersion && !question.submitted)
  await completeIndex(p, (i) => i.revision >= revision && matches(p, question.key, i))
  const field = p.dock.locator('.question input')
  if (!(await field.isVisible())) await p.activate(p.dock.locator('.interaction-banner-main'))
  await field.waitFor()
  return { field, question, submit: button(p.dock, '提交答案') }
}
async function incomplete(p, row) {
  const { page, base } = p
  const { field, question, submit } = row
  const call = base + '/pending'
  const before = version(p)
  const resume = Promise.withResolvers()
  let valid = false
  let held = false
  await page.route(call, async (route) => {
    const req = route.request()
    if (req.method() !== 'GET' || req.headers()['x-rc-device'] !== p.device) return route.abort()
    if (held) {
      await resume.promise
      return route.fallback()
    }
    held = true
    const real = await route.fetch({ maxRedirects: 0, maxRetries: 0 })
    const index = await real.json()
    valid = real.ok() && matches(p, question.key, index) && index.revision > before
    await route.fulfill({ json: { ...index, complete: false, items: [] } })
  })
  let refresh
  try {
    await marker(p, 'partial')
    await until(() => submit.isDisabled())
    assert.ok(valid && (await field.isVisible()) && (await field.inputValue()) === draft && intact(p))
    refresh = await marker(p, 'refresh')
  } finally {
    resume.resolve()
  }
  await completeIndex(p, (i) => i.revision >= refresh && matches(p, question.key, i))
  await until(() => submit.isEnabled())
  check(
    'W18-742',
    (await field.inputValue()) === draft && intact(p),
    '真实同题索引仅首次受控标为不完整且临时空，答复禁用并保留含首尾空格的草稿。后续真实完整索引恢复同题可编辑，未提交或探测响应锁',
  )
}
// Both servers allocate a new key when the same raw ID is reissued after
// cancellation. Only the separate projection variant restores the old visible
// key and version to distinguish draft disposal from allocation of a new key.
async function project(p, question) {
  const first = p.base + '/pending',
    second = p.path + '/interactions'
  let renewed,
    scoped = false
  for (const endpoint of [first, second])
    await p.page.route(endpoint, async (route) => {
      const req = route.request()
      if (req.method() !== 'GET' || req.headers()['x-rc-device'] !== p.device) return route.abort()
      const raw = await route.fetch({ maxRedirects: 0, maxRetries: 0 })
      const data = await raw.json()
      if (!raw.ok() || data.targetId !== p.target || data.epoch !== p.epoch) return route.abort()
      if (endpoint === first && data.items.length) {
        renewed = one(item(data).pendingKeys)
        if (!renewed || renewed === question.key || !matches(p, renewed, data)) return route.abort()
        item(data).pendingKeys = [question.key]
      } else if (endpoint === second && data.pending.length) {
        const value = one(data.pending)
        if (
          !renewed ||
          value.key !== renewed ||
          value.contextVersion === question.contextVersion ||
          value.method !== question.method ||
          data.threadId !== p.thread
        )
          return route.abort()
        data.pending = [question]
        scoped = true
      }
      await route.fulfill({ json: data })
    })
  return () => renewed && scoped
}
async function retire(p, { question }) {
  await clear(p, 'retire')
  const applied = process.env.RC_TASK_SCENARIO === 'projection' ? await project(p, question) : null
  const next = await load(p, 'again')
  const blank = (await next.field.inputValue()) === '' && (await next.submit.isDisabled()) && intact(p)
  if (applied) {
    check(
      'W18-743',
      applied() &&
        next.question.key === question.key &&
        next.question.contextVersion === question.contextVersion &&
        blank,
      '完整空索引退场后再次收到同原生号，受控将 H070 与 H091 的展示恢复到原始键和同内容版本。原答复草稿未复现，未提交，不推断未决响应锁',
    )
  } else {
    check(
      'W18-743',
      next.question.key !== question.key && next.question.contextVersion !== question.contextVersion && blank,
      '完整空索引退场后再投同原生号，实读两端分配新键和新版本，输入空并禁止发送。仅证实未串稿，旧键清除另由受控展示核对',
    )
  }
}
async function change(p, row) {
  const { page, activate } = p
  const appearance = api + 'appearance'
  if (narrow) await activate(button(page, '展开导航侧栏'))
  const [first] = await Promise.all([
    page.waitForResponse((r) => r.url() === appearance && r.request().method() === 'GET'),
    activate(button(page, '系统设置')),
  ])
  assert.ok(first.ok() && (await first.json()).revision === 0)
  const panel = page.getByRole('dialog', { name: '系统设置', exact: true })
  await activate(panel.getByRole('tab', { name: '交互', exact: true }))
  const select = panel.getByLabel('待处理交互', { exact: true })
  assert.equal(await select.inputValue(), 'true')
  await select.selectOption('false')
  let edits = 0
  // Permit exactly one first-revision presentation edit on this temporary device.
  await page.route(appearance, async (route) => {
    const req = route.request()
    if (req.method() === 'GET') return route.fallback()
    if (req.method() !== 'PUT' || req.headers()['x-rc-device'] !== p.device || edits++) return route.abort()
    const body = req.postDataJSON()
    if (
      body.revision !== 0 ||
      body.settings?.autoInteractionPopup !== false ||
      body.settings.mutedSessions?.length !== 0
    )
      return route.abort()
    return route.continue()
  })
  const [result] = await Promise.all([
    page.waitForResponse((r) => r.url() === appearance && r.request().method() === 'PUT'),
    activate(button(panel, '保存设置')),
  ])
  assert.equal(edits, 1)
  if (mode === 'rust') {
    assert.equal(result.status(), 422)
    await panel.getByRole('alert').filter({ hasText: '个人设置未确认保存' }).waitFor()
    await activate(button(panel, '关闭设置'))
    await panel.waitFor({ state: 'detached' })
    check(
      'FE7.draft.appearance.blocked',
      (await row.field.isVisible()) && (await row.field.inputValue()) === draft && intact(p),
      'Rust 拒绝原样设置请求，未切换布局。关闭设置后原稿保留，不以本地改写替代设置成功',
    )
    return
  }
  assert.ok(result.ok() && (await result.json()).settings.autoInteractionPopup === false)
  await panel.getByText('已保存', { exact: true }).waitFor()
  await activate(button(panel, '关闭设置'))
  await panel.waitFor({ state: 'detached' })
  await p.dock.waitFor({ state: 'detached' })
  const count = p.details.length
  await open(p)
  const inline = page.locator('.reader-inline-interaction')
  const field = inline.locator('.question input')
  await field.waitFor()
  await until(() => p.details.length > count)
  const current = one((await latest(p)).pending)
  check(
    'W18-732',
    current.key === row.question.key &&
      current.contextVersion === row.question.contextVersion &&
      (await field.inputValue()) === draft &&
      (await button(inline, '提交答案').isEnabled()) &&
      intact(p),
    '在浮窗编辑草稿，真实保存会话内展示并打开同会话。H091 同键同版本重读原样复用，未测无版本分支',
  )
}
async function run(p) {
  await clear(p, 'remove')
  const row = await load(p, 'draft')
  await row.field.fill(draft)
  await until(() => row.submit.isEnabled())
  if (process.env.RC_TASK_SCENARIO === 'switch') await change(p, row)
  else {
    if (process.env.RC_TASK_SCENARIO === 'retire') await incomplete(p, row)
    await retire(p, row)
  }
  await clear(p, 'end')
}
await pair(() => client(narrow, run))
