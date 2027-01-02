import assert from 'node:assert/strict'
import { once } from 'node:events'
import { createConnection } from 'node:net'
import { api, mode, narrow, fixture, pair, check } from './registry_fixture.mjs'
import { attach, permit, settings } from './status_controls_pair.mjs'
const socketPath = process.env.RC_PLAN_FIXTURE_SOCKET
delete process.env.RC_PLAN_FIXTURE_SOCKET
const s = {}
const ids = []
let expected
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
function guard(req) {
  if (permit(s, req)) return true
  if (!expected || mode !== 'python' || req.method() !== 'PATCH' || req.url() !== s.path + '/settings')
    return false
  const { connectionEpoch, operationId, ...fields } = req.postDataJSON()
  if (!operationId || connectionEpoch !== s.epoch || ids.includes(operationId)) return false
  try {
    assert.deepEqual(fields, expected)
  } catch {
    return false
  }
  ids.push(operationId)
  expected = null
  return true
}
async function change(fields) {
  const { page, applyPolicy, activate, requests, path, base, strip } = s
  const start = requests.length
  expected = fields
  const [response] = await Promise.all([
    page.waitForResponse((r) => r.url() === s.path + '/settings' && r.request().method() === 'PATCH'),
    activate(applyPolicy),
  ])
  const receipt = await response.json()
  await s.settings.waitFor({ state: 'detached' })
  await strip.locator('.model-control:not(:disabled)').first().waitFor()
  const subset = requests.slice(start)
  assert.ok(
    [path + '/control', base + '/operations', api + 'targets'].every(
      (p) => subset.includes(p) && subset.indexOf(p) < subset.indexOf(path + '/settings'),
    ),
  )
  return (
    response.ok() &&
    !expected &&
    receipt.operationId === ids.at(-1) &&
    receipt.threadId === s.id &&
    receipt.targetId === base.split('/').at(-1) &&
    receipt.state === 'confirmed' &&
    receipt.action === 'permissions'
  )
}
const label = (profile) => s.settings.getByText('当前权限模式：' + profile, { exact: true })
const reads = () => s.requests.filter((u) => u === s.path + '/permission-profiles').length
async function open() {
  const { page, activate, model, settings: panel, profile, applyPolicy, path } = s
  const [response] = await Promise.all([page.waitForResponse(path + '/permission-profiles'), activate(model)])
  const data = await response.json()
  assert.ok(
    response.ok() &&
      data.current === null &&
      data.items.some((p) => p.id === 'fixture-current' && p.allowed) &&
      data.items.some((p) => p.id === 'fixture-other' && p.allowed),
  )
  await panel.waitFor()
  await panel.getByText('读取原生配置…', { exact: true }).waitFor({ state: 'detached' })
  await label('未知').waitFor()
  assert.ok(
    (await profile.isEnabled()) && (await profile.inputValue()) === '' && (await applyPolicy.isDisabled()),
  )
}
async function external(name, value) {
  const [response] = await Promise.all([
    s.page.waitForResponse(
      async (r) =>
        r.url() === s.path + '/control' && r.ok() && (await r.json()).thread.permissionProfile === value,
    ),
    signal(name),
  ])
  const data = await response.json()
  assert.ok(data.thread.id === s.id && data.epoch === s.epoch && data.thread.attached)
  await s.strip
    .locator('.permission-control[title="权限 ' + (value ?? '未知') + '"]')
    .waitFor({ state: 'attached' })
}
async function run(page, writes, activate) {
  await attach(s, page, writes, activate)
  const { profile, applyPolicy } = s
  if (mode === 'rust') {
    await settings(s, s.model)
    check(
      'FE8.Rust.profile.blocked',
      (await profile.isDisabled()) && (await applyPolicy.isDisabled()) && !s.writesOnly().length,
      '权限目录占位，不能代选原生模式，未进入需要真实目录的预检',
    )
    await activate(s.upper)
    return
  }
  await open()
  await external('current', 'fixture-current')
  check(
    'W20-176',
    (await label('fixture-current').isVisible()) &&
      (await profile.inputValue()) === '' &&
      (await applyPolicy.isDisabled()) &&
      reads() === 1,
    '目录没有 current，收到真实同域的权限变更后说明使用会话字段，不代选任何模式',
  )
  await profile.selectOption('fixture-current')
  check(
    'W20-232',
    (await label('fixture-current').isVisible()) &&
      (await profile.inputValue()) === 'fixture-current' &&
      (await applyPolicy.isEnabled()) &&
      (await change({ permissions: 'fixture-current' })) &&
      ids.length === 1,
    '主动选择与回退说明同名的获准项，继续控制预检且仅提交命名权限，得到同域确认',
  )
  await external('clear', null)
  await open()
  await external('restore', 'fixture-current')
  assert.ok(await label('fixture-current').isVisible())
  await profile.selectOption('fixture-other')
  await external('change', 'fixture-next')
  check(
    'W20-233',
    (await label('fixture-next').isVisible()) &&
      !(await label('fixture-current').count()) &&
      (await profile.inputValue()) === 'fixture-other' &&
      reads() === 2 &&
      (await change({ permissions: 'fixture-other' })) &&
      ids.length === 2 &&
      s.writesOnly().length === 2,
    '同范围外部权限改变只更新说明，预选不变，主动应用仅提交仍被选中的命名权限',
  )
}
await pair(() => fixture(narrow, run, guard))
