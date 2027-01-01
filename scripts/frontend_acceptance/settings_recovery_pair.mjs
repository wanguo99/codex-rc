import assert from 'node:assert/strict'
import { api, mode, narrow, fixture, pair, check } from './registry_fixture.mjs'
import { attach, permit, settings, closeSettings } from './status_controls_pair.mjs'
const s = {}
const ids = []
let armed = false
function guard(req) {
  if (permit(s, req)) return true
  if (!armed || mode !== 'python' || req.url() !== s.path + '/settings' || req.method() !== 'PATCH')
    return false
  const { operationId, connectionEpoch, permissions, ...other } = req.postDataJSON()
  if (
    !operationId ||
    ids.includes(operationId) ||
    ids.length >= 2 ||
    connectionEpoch !== s.epoch ||
    permissions !== 'fixture-next' ||
    Object.keys(other).length
  )
    return false
  armed = false
  ids.push(operationId)
  return true
}
async function submit() {
  assert.ok(!armed && (await s.applyPolicy.isEnabled()))
  armed = true
  const [response] = await Promise.all([
    s.page.waitForResponse((r) => r.url() === s.path + '/settings' && r.request().method() === 'PATCH'),
    s.activate(s.applyPolicy),
  ])
  const receipt = await response.json()
  assert.ok(
    !armed &&
      response.ok() &&
      receipt.operationId === ids.at(-1) &&
      receipt.targetId === s.base.split('/').at(-1) &&
      receipt.threadId === s.id &&
      receipt.action === 'permissions',
  )
  return receipt
}
// Drop one already-confirmed HTTP receipt after the isolated server returns it.
// Only the application loses that response. Observe and then release actual
// readbacks, without synthesizing any success or replacing a signed request.
async function loseReceipt() {
  await s.page.evaluate(
    ({ path, operations }) => {
      if ([path, operations].some((url) => new URL(url).origin !== location.origin))
        throw Error('unexpected origin')
      const original = window.fetch
      let release
      const wait = new Promise((resolve) => {
        release = resolve
      })
      const state = { lost: false, verified: false }
      let checkURL
      window.receiptProbe = {
        state,
        release() {
          window.fetch = original
          release()
        },
      }
      window.fetch = async (...args) => {
        const r = await original(...args)
        if (r.url === path && args[1]?.method === 'PATCH') {
          if (state.lost || !r.ok) throw Error('unexpected response')
          const receipt = await r.clone().json()
          if (!receipt.operationId || receipt.state !== 'confirmed') throw Error('missing test receipt')
          checkURL = operations + '/' + encodeURIComponent(receipt.operationId)
          state.lost = true
          throw new TypeError('synthetic lost response')
        }
        if (
          state.lost &&
          args[1]?.method === 'GET' &&
          (r.url === checkURL || r.url.startsWith(operations + '?'))
        ) {
          const record = await r.clone().json()
          if (
            r.url === checkURL &&
            r.ok &&
            record.state === 'confirmed' &&
            operations + '/' + encodeURIComponent(record.operationId) === checkURL
          )
            state.verified = true
          await wait
        }
        return r
      }
    },
    { path: s.path + '/settings', operations: s.base + '/operations' },
  )
}
async function recovery() {
  const { page, settings: view, profile, applyPolicy, model, upper, requests, path, base } = s
  await profile.selectOption('fixture-next')
  const refused = await submit()
  const alert = view.getByRole('alert')
  await view.getByText('操作未执行。', { exact: true }).waitFor()
  await view.locator('button.primary:not(:disabled)').filter({ hasText: '应用权限模式' }).waitFor()
  check(
    'W20-205',
    refused.state === 'rejected' &&
      ids.length === 1 &&
      (await view.isVisible()) &&
      (await profile.inputValue()) === 'fixture-next' &&
      (await alert.innerText()) === '操作未执行。' &&
      (await applyPolicy.isEnabled()),
    '权限在服务端复查时变更，真实回执拒绝，保留可见选择并解除保存锁，没有自动重试',
  )
  await loseReceipt()
  const start = requests.length
  try {
    const confirmed = await submit()
    const slice = requests.slice(start)
    const write = slice.indexOf(path + '/settings')
    await view.getByText('操作结果待核对，请勿重复提交。', { exact: true }).waitFor()
    check(
      'W20-209',
      ids.length === 2 &&
        confirmed.state === 'confirmed' &&
        [api + 'targets', path + '/control', base + '/operations'].every(
          (p) => slice.includes(p) && slice.indexOf(p) < write,
        ) &&
        !(await view.getByText('操作未执行。', { exact: true }).count()),
      '仅在人工重新应用后以新操作号复查设置，清除前次错误。服务器接受，浏览器故意丢弃本次回执',
    )
    await page.waitForFunction(() => window.receiptProbe.state.verified)
    check(
      'W20-206',
      (await view.isVisible()) &&
        (await alert.innerText()) === '操作结果待核对，请勿重复提交。' &&
        (await profile.inputValue()) === 'fixture-next' &&
        (await applyPolicy.isDisabled()) &&
        ids.length === 2,
      '真实确认回执丢失，保留未决选择，禁用重复应用。观测到原操作号只读核对请求和确认结果',
    )
  } finally {
    await page.evaluate(() => window.receiptProbe.release())
  }
  await s.strip.locator('.permission-control[title="权限 fixture-next"]').waitFor({ state: 'attached' })
  assert.ok(await closeSettings(s, model, () => upper.press('Enter')))
  await s.strip.locator('.model-control:not(:disabled)').first().waitFor()
  await settings(s, model, 'Enter', 'fixture-next')
  check(
    'FE8.recovery.profile',
    (await profile.inputValue()) === 'fixture-next' && (await applyPolicy.isDisabled()) && ids.length === 2,
    '手动关闭后重开，目录已确认该模式，不可重复应用，未重放写入',
  )
}
async function run(page, writes, activate) {
  await attach(s, page, writes, activate)
  await settings(s, s.model, 'Enter')
  if (mode === 'python') await recovery()
  else
    check(
      'FE8.Rust.recovery.blocked',
      (await s.profile.isDisabled()) && (await s.applyPolicy.isDisabled()),
      'Rust 权限目录占位，禁用选择及应用，不构造服务端拒绝或回执丢失',
    )
  check(
    'FE8.recovery.count',
    !armed && ids.length === (mode === 'python' ? 2 : 0) && s.writesOnly().length === ids.length,
    '只允许显式操作。原生端按实际帧数独立核对，无自动重放',
  )
}
await pair(() => fixture(narrow, run, guard))
