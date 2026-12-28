import assert from 'node:assert/strict'
import { button, field, fixture, narrow, pair, check } from './registry_fixture.mjs'
import { init, peers, permit } from './receipt_targets_pair.mjs'
import { stage, until } from './interaction_pair.mjs'

const variant = process.env.RC_TASK_SCENARIO
const late = variant.startsWith('late-')
const tick = (page) =>
  page.evaluate(() => new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r))))
const draft = '  Synthetic unsent draft  '
const message = 'Synthetic draft review unavailable.'
const input = (page) => field(page, '会话消息输入')
async function open(page, activate, p, row = p.row) {
  if (narrow && (await button(page, '返回会话列表').isVisible())) await activate(button(page, '返回会话列表'))
  const active = page.waitForResponse(
    (r) => r.ok() && r.request().method() === 'GET' && r.url() === p.path + '/control',
  )
  await activate(row.locator('.thread-row'))
  const control = await (await active).json()
  assert.ok(control.epoch === p.epoch && control.targetId === p.target && control.thread.id === p.thread)
  await until(() => input(page).isEditable())
  assert.equal(await input(page).inputValue(), '')
}

async function rotate(page, a, versions) {
  if (narrow) await button(page, '返回会话列表').tap()
  const previous = a.epoch
  await stage('offline')
  await a.row.waitFor({ state: 'detached' })
  await until(() => !versions()?.[a.target])
  const history = page.waitForResponse((r) => r.ok() && r.url().startsWith(a.base + '/threads?'))
  const [active] = await Promise.all([
    page.waitForResponse(
      async (r) => {
        if (!r.ok() || r.url() !== a.base + '/active-threads') return false
        const v = await r.json().catch(() => null)
        return v?.targetId === a.target && v.epoch !== previous && v.loadedIds?.includes(a.thread)
      },
      { timeout: 18000 },
    ),
    stage('rotate'),
    history.then(() => stage('scan')),
  ])
  const current = (await active.json()).epoch
  await until(() => versions()?.[a.target]?.epoch === current)
  a.epoch = current
}

// Arm the exact GET on explicit activation, never intercept a concurrent
// seen PATCH. Both requests must read the same real account and new epoch.
function control(button, { path, id, epoch, scope, message, variant }) {
  const native = window.fetch
  const state = (window.draftRead = { clicks: 0, reads: 0, verified: 0 })
  const gate = Promise.withResolvers()
  window.releaseDraft = gate.resolve
  const label = button.textContent.trim()
  document.addEventListener(
    'click',
    (event) => {
      if (event.target.closest('button')?.textContent.trim() === label) state.clicks++
    },
    { capture: true },
  )
  window.fetch = async function (input, options) {
    if (
      options?.method !== 'GET' ||
      new URL(input, location.href).href !== path ||
      state.reads >= state.clicks
    )
      return Reflect.apply(native, this, arguments)
    const attempt = ++state.reads
    const result = await Reflect.apply(native, this, arguments)
    const body = await result.clone().json()
    if (!result.ok || body.epoch !== epoch || body.targetId !== id || body.scope !== scope) return result
    state.verified++
    if (attempt === 1 && variant.startsWith('late-')) {
      await gate.promise
      window.draftDelivered = true
      // Return a local copy even if the real request was cancelled in the
      // meantime. The reader must still reject a reply for an old selection.
      if (variant === 'late-success')
        return new Response(JSON.stringify(body), { headers: { 'Content-Type': 'application/json' } })
    }
    if (attempt === 1)
      return new Response(JSON.stringify({ detail: message }), {
        status: 422,
        headers: { 'Content-Type': 'application/json' },
      })
    return result
  }
}
async function run(page, writes, activate) {
  const prefs = []
  page.on('response', (r) => {
    if (r.ok() && r.request().method() === 'GET' && r.url().endsWith('/preferences')) prefs.push(r)
  })
  const versions = await init(page, activate)
  const [a, b] = peers
  const original = await until(async () => {
    const r = prefs.find((v) => v.url() === a.base + '/preferences')
    if (!r) return
    const data = await r.json()
    return data.epoch === a.epoch && data.targetId === a.target && data.scope
  })
  await open(page, activate, a)
  await input(page).fill(draft)
  await open(page, activate, b)
  await rotate(page, a, versions)
  const row = page
    .locator('.thread-entry')
    .filter({ has: page.getByText('renewed current', { exact: true }) })
  await open(page, activate, a, row)
  const restore = button(page, '恢复上次草稿')
  await restore.waitFor()
  await restore.evaluate(control, {
    path: a.base + '/preferences',
    id: a.target,
    epoch: a.epoch,
    scope: original,
    message,
    variant,
  })
  await activate(restore)
  await page.waitForFunction(() => window.draftRead.verified === 1)
  const alert = page.getByText(message, { exact: true })
  const accessibleAlerts = page.getByRole('alert').filter({ hasText: message })
  let shown = false,
    visible = false,
    inList = false,
    accessible = 0
  if (late) {
    assert.ok((await restore.isDisabled()) && !(await alert.count()))
  } else {
    await until(() => restore.isEnabled())
    await alert.first().waitFor({ state: 'attached' })
    inList = await alert.evaluateAll((items) => items.some((el) => !!el.closest('.thread-list')))
    accessible = await accessibleAlerts.count()
    visible = await accessibleAlerts.first().isVisible()
    shown =
      visible &&
      accessible === 1 &&
      !inList &&
      (await page.locator('.composer').getByText(message, { exact: true }).isVisible())
  }
  const initial = await page.evaluate(() => window.draftRead)
  assert.deepEqual(initial, { clicks: 1, reads: 1, verified: 1 })
  assert.equal(await input(page).inputValue(), '')
  let clean = true
  if (variant !== 'retry') {
    await open(page, activate, b)
    await input(page).fill('Independent beta draft')
    if (late) {
      await page.evaluate(() => window.releaseDraft())
      await page.waitForFunction(() => window.draftDelivered)
    }
    await tick(page)
    clean =
      !(await alert.count()) &&
      !(await restore.count()) &&
      (await input(page).inputValue()) === 'Independent beta draft'
    await open(page, activate, a, row)
    await until(() => restore.isEnabled())
    clean = clean && !(await alert.count()) && (await input(page).inputValue()) === ''
  }
  const safe =
    (await restore.isVisible()) &&
    (await restore.isEnabled()) &&
    (await input(page).isEditable()) &&
    (await input(page).inputValue()) === ''
  await activate(restore)
  await until(async () => (await input(page).inputValue()) === draft && !(await restore.count()))
  const final = await page.evaluate(() => window.draftRead)
  assert.deepEqual(final, { clicks: 2, reads: 2, verified: 2 })
  assert.equal(writes.filter((url) => url.endsWith('/messages') || url.endsWith('/responses')).length, 0)
  await tick(page)
  const cleared = !(await alert.count())
  check(
    'W15-104.retry',
    safe && (await input(page).inputValue()) === draft && !(await restore.count()),
    '仅再次点击后同代次 H073 返回原账号，空编辑器恢复含前后空格的原文，入口消失，无消息或答复写入',
  )
  if (late) {
    check(
      'W15-105',
      safe && clean && cleared,
      '真实同账号新代次复查开始，切到同号独立目标输入新草稿，再迟交旧' +
        (variant === 'late-error' ? '受控 422' : '成功回包') +
        '。新文字未改、无旧错误，切回原目标仍需手动恢复且只能填入原文字',
    )
    return
  }
  check(
    'FE6.draft.retry',
    safe,
    '两次手动恢复均实读同账号新代次，首次受控 422 未填入，按钮解锁，重试后文字及空格一致。首个错误在列表 ' +
      inList +
      '，可见 ' +
      visible +
      '，可访问警报 ' +
      accessible +
      '，切换隔离 ' +
      (variant === 'retry' ? '未切换' : String(clean)) +
      '，重试后清除 ' +
      cleared,
  )
  check(
    'W15-106',
    shown && safe,
    '当前会话和代次未变，明确恢复草稿时首个 H073 实读成功后受控拒绝。无需离开聊天即能看到警报并手动重试',
  )
  check(
    'FE6.draft.clear',
    clean && cleared,
    variant === 'retry'
      ? '手动重试成功后原错误已清除'
      : '切到独立目标及返回原目标均不残留旧错误，未误填文字，手动重试成功后仍无旧错误',
  )
}
await pair(() => fixture(narrow, run, permit))
