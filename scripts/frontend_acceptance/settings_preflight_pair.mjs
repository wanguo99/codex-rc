import assert from 'node:assert/strict'
import { once } from 'node:events'
import { createConnection } from 'node:net'
import { api, button, mode, narrow, fixture, pair, check } from './registry_fixture.mjs'
import { attach, permit, settings, closeSettings } from './status_controls_pair.mjs'
const socketPath = process.env.RC_PLAN_FIXTURE_SOCKET
delete process.env.RC_PLAN_FIXTURE_SOCKET
const s = {}
async function signal(name) {
  assert.ok(socketPath?.endsWith('/plan.sock'))
  const socket = createConnection(socketPath)
  try {
    const done = once(socket, 'data', { signal: AbortSignal.timeout(8000) })
    socket.write(name + '\n')
    assert.equal((await done)[0].toString(), 'ok')
  } finally {
    socket.destroy()
  }
}
let canMute = false
let seq = 0
let revision
const appearance = api + 'appearance'
const exact = (root, text) => root.getByText(text, { exact: true })
function guard(req) {
  if (permit(s, req)) return true
  if (!canMute || req.method() !== 'PUT' || req.url() !== appearance || mode !== 'python') return false
  const { revision, settings } = req.postDataJSON()
  if (revision !== 0 || settings?.mutedSessions?.length !== 1) return false
  const [entry] = settings.mutedSessions
  if (entry.target !== s.base.split('/').at(-1) || entry.threadId !== s.id) return false
  canMute = false
  return true
}
async function advance(name) {
  await signal(name)
  await s.page
    .locator('.transcript')
    .getByText(
      'alpha paired message' + Array.from({ length: ++seq }, (_, i) => ' delta' + (i + 1)).join(''),
      { exact: true },
    )
    .waitFor()
}
async function mute() {
  const { page, activate } = s
  const row = page.locator('.thread-entry').filter({ has: exact(page, 'alpha current') })
  if (narrow) await activate(button(page, '返回会话列表'))
  await activate(row.locator('.row-more'))
  canMute = true
  const [response] = await Promise.all([
    page.waitForResponse((r) => r.url() === appearance && r.request().method() === 'PUT'),
    activate(button(row, '勿扰')),
  ])
  const saved = await response.json()
  assert.ok(response.ok() && !canMute && saved.revision === 1)
  assert.deepEqual(saved.settings.mutedSessions, [{ target: s.base.split('/').at(-1), threadId: s.id }])
  await row.getByLabel('已勿扰').waitFor()
  if (narrow) await activate(row)
}
// Preserve every request and real response. Pause the first control fetch
// initiated by the explicit click until the native wait flag has arrived.
async function beforeDispatch(entry, stage) {
  const { page, path, base, id, epoch, activate } = s
  const targetId = base.split('/').at(-1)
  const control = path + '/control'
  const operations = base + '/operations?' + new URLSearchParams({ threadId: id })
  const targets = api + 'targets'
  await entry.evaluate(
    (el, { url, epoch, targetId, id }) => {
      const original = window.fetch
      if (new URL(url).origin !== location.origin) throw Error('unexpected target')
      let armed = false
      el.addEventListener(
        'click',
        () => {
          armed = true
        },
        { once: true, capture: true },
      )
      let release
      const wait = new Promise((resolve) => {
        release = resolve
      })
      const state = (window.preflight = {
        blocked: false,
        release() {
          window.fetch = original
          release()
        },
      })
      window.fetch = async (...args) => {
        if (armed && args[1]?.method === 'GET' && new URL(args[0], location.origin).href === url) {
          armed = false
          state.blocked = true
          await wait
          const response = await original(...args)
          const view = await response.clone().json()
          state.verified =
            response.ok &&
            view.targetId === targetId &&
            view.epoch === epoch &&
            view.thread.id === id &&
            view.thread.pendingUncertain &&
            view.thread.flags.includes('waitingOnUserInput')
          return response
        }
        return original(...args)
      }
    },
    { url: control, epoch, targetId, id },
  )
  const recorded = []
  const observe = (response) => {
    if ([control, operations, targets].includes(response.url())) recorded.push(response)
  }
  page.on('response', observe)
  const started = performance.now()
  try {
    await activate(entry)
    await page.waitForFunction(() => window.preflight.blocked)
    assert.ok(await s.upper.isDisabled())
    await advance(stage)
  } finally {
    await page.evaluate(() => window.preflight.release())
  }
  const failure = exact(s.settings, '会话状态已变化，请刷新后重新操作。')
  await failure.waitFor()
  page.off('response', observe)
  const elapsed = performance.now() - started
  assert.ok(
    await page.evaluate(() => {
      const ok = window.preflight.verified
      delete window.preflight
      return ok
    }),
  )
  const read = async (url) => {
    const response = recorded.find((r) => r.url() === url)
    assert.ok(response?.ok() && response.request().method() === 'GET')
    return response.json()
  }
  const [view, journal, index] = await Promise.all([control, operations, targets].map(read))
  const target = index.items.find((item) => item.id === targetId)
  const t = view.thread
  return (
    elapsed < 15000 &&
    target.manageable &&
    target.connectionState === 'online' &&
    target.configRevision === revision &&
    Number.isSafeInteger(revision) &&
    !journal.items.length &&
    view.targetId === targetId &&
    view.epoch === epoch &&
    t.id === id &&
    t.attached &&
    t.pendingUncertain &&
    t.needsAttention &&
    !t.pendingCount &&
    t.flags.includes('waitingOnUserInput') &&
    !s.writesOnly().length
  )
}
async function preflight(policy) {
  const { choice, effort, profile, apply, applyPolicy, fast, settings: panel, upper, activate, model } = s
  await settings(s, model)
  const notice = exact(panel, '请先处理实际待交互请求，无法通过更改权限跳过审批。')
  await choice.selectOption('demo-next')
  await effort.selectOption('high')
  await profile.selectOption('fixture-next')
  assert.ok((await apply.isEnabled()) && (await applyPolicy.isEnabled()))
  const failed = await beforeDispatch(policy ? applyPolicy : apply, policy ? 'policy' : 'model')
  const locked = async () =>
    (await apply.isDisabled()) &&
    (await applyPolicy.isDisabled()) &&
    (await fast.isDisabled()) &&
    !s.writesOnly().length
  const retained = async () =>
    (await upper.isEnabled()) &&
    (await choice.inputValue()) === 'demo-next' &&
    (await effort.inputValue()) === 'high' &&
    (await profile.inputValue()) === 'fixture-next'
  if (policy) {
    check(
      'W20-198',
      failed,
      '显式应用权限后控制、操作与在线目标三路 GET，真实同域待处理范围变化阻止权限 PATCH',
    )
    check(
      'W20-188',
      (await locked()) && (await retained()) && !(await notice.count()),
      '已保存仅当前会话勿扰，状态未核清时隐藏待办说明，保留选择但继续禁止写入',
    )
  } else {
    check(
      'W20-197',
      failed,
      '显式应用模型后控制、操作与在线目标三路 GET，真实同域待处理范围变化阻止模型 PATCH',
    )
    await notice.waitFor()
    check(
      'W20-187',
      (await locked()) && (await notice.isVisible()),
      '仅有原生等待标记且无可核对的实际请求，模型和权限及快速档都不可应用',
    )
    check(
      'W20-207',
      (await retained()) &&
        (await panel.getByRole('alert').textContent()) === '会话状态已变化，请刷新后重新操作。',
      '窗口保留两组选择，预检错误原文可读且保存锁释放，写资格独立禁用',
    )
  }
  await advance(policy ? 'finish' : 'clear')
  await panel.locator('button.primary:not(:disabled)').filter({ hasText: '应用模型' }).waitFor()
  assert.ok((await applyPolicy.isEnabled()) && !s.writesOnly().length && (await retained()))
  assert.ok(await closeSettings(s, model, () => activate(upper)))
}
async function run(page, writes, activate) {
  const initial = page.waitForResponse(api + 'targets')
  await attach(s, page, writes, activate)
  const target = (await (await initial).json()).items.find((row) => row.id === s.base.split('/').at(-1))
  revision = target.configRevision
  if (mode === 'rust') {
    await settings(s, s.model)
    check(
      'FE8.Rust.preflight.blocked',
      (await s.apply.isDisabled()) && (await s.applyPolicy.isDisabled()) && !s.writesOnly().length,
      '占位目录下无可提交设置，未进入需真实设置的预检',
    )
    await activate(s.upper)
    return
  }
  await preflight(false)
  await mute()
  await preflight(true)
  assert.equal(writes.filter((url) => url === appearance).length, 1)
}
await pair(() => fixture(narrow, run, guard))
