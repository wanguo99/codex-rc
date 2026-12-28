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
  const { page, apply, activate, requests, path, base, strip } = s
  const start = requests.length
  expected = fields
  const [response] = await Promise.all([
    page.waitForResponse((r) => r.url() === s.path + '/settings' && r.request().method() === 'PATCH'),
    activate(apply),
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
    receipt.action === 'settings'
  )
}
const speed = async (on) => (await s.fast.getAttribute('aria-checked')) === String(on)
const catalogs = () =>
  s.requests.filter((u) => u === s.path + '/models' || u === s.path + '/permission-profiles').length
async function external() {
  const { page, choice, effort, profile, path, strip, settings: view } = s
  assert.ok(await speed(true))
  await effort.selectOption('high')
  await choice.selectOption('demo-next')
  await choice.selectOption('demo')
  check(
    'W20-234',
    (await choice.inputValue()) === 'demo' &&
      (await effort.inputValue()) === 'low' &&
      (await speed(true)) &&
      !ids.length,
    '从原模型的非默认强度切到另一模型再切回，采用当前目录的默认强度，暂不提交',
  )
  await effort.selectOption('medium')
  await profile.selectOption('fixture-other')
  const [updated] = await Promise.all([
    page.waitForResponse(async (r) => {
      if (!r.ok() || r.url() !== path + '/control') return false
      return (await r.json().catch(() => null))?.thread?.model === 'demo-next'
    }),
    signal('external'),
  ])
  const data = await updated.json()
  assert.ok(
    data.thread.id === s.id &&
      data.epoch === s.epoch &&
      data.thread.attached &&
      data.thread.status === 'active',
  )
  await strip.locator('.model-control[aria-label="模型与权限：demo-next"]').waitFor({ state: 'attached' })
  check(
    'W20-227',
    (await choice.inputValue()) === 'demo' && catalogs() === 2 && !ids.length,
    '同域原生模型已改变，保留窗口内本地模型，不重读目录',
  )
  check(
    'W20-228',
    data.thread.reasoningEffort === 'high' && (await effort.inputValue()) === 'medium' && catalogs() === 2,
    '原生推理更新为 high，窗口仍保留预选 medium',
  )
  check(
    'W20-229',
    data.thread.serviceTier === null && (await speed(true)) && catalogs() === 2,
    '原生端已清空档位，窗口内临时开关保持开启',
  )
  check(
    'W20-230',
    data.thread.permissionProfile === 'fixture-next' &&
      (await view.getByText('当前权限模式：fixture-current', { exact: true }).isVisible()) &&
      (await profile.inputValue()) === 'fixture-other' &&
      catalogs() === 2,
    '同会话权限变化后保留本次已读目录的当前项和本地待选项',
  )
}
async function pending() {
  const { choice, effort, profile, apply, applyPolicy, fast, settings: view } = s
  const notice = view.getByText('请先处理实际待交互请求，无法通过更改权限跳过审批。', { exact: true })
  const locked = async () =>
    (await apply.isDisabled()) && (await applyPolicy.isDisabled()) && (await fast.isDisabled()) && !ids.length
  await signal('pending')
  await notice.waitFor()
  check(
    'W20-186',
    (await locked()) && (await notice.isVisible()) && !s.writesOnly().length,
    '合成待办到达时禁止应用模型与权限，显示先处理待办的说明，无审批或其它写入',
  )
  await profile.selectOption('fixture-current')
  await profile.selectOption('fixture-other')
  await choice.selectOption('demo-next')
  check(
    'W20-185',
    (await choice.inputValue()) === 'demo-next' &&
      (await profile.inputValue()) === 'fixture-other' &&
      (await locked()),
    '写入暂不可用仍可预选目录模型和命名权限，快速档和应用按钮保持禁用',
  )
  await choice.selectOption('')
  check(
    'W20-243',
    (await choice.inputValue()) === '' && (await speed(false)) && (await locked()),
    '只读时清空预选模型，暂存的快速档位撤下，应用仍禁用',
  )
  await choice.selectOption('demo')
  check(
    'W20-244',
    (await choice.inputValue()) === 'demo' && (await speed(false)) && (await locked()),
    '只读预选回有快速档位的原模型，没有自动再开启或派发',
  )
  await effort.selectOption('medium')
  await signal('resolved')
  await notice.waitFor({ state: 'detached' })
  await view.locator('button.primary:not(:disabled)').filter({ hasText: '应用模型' }).waitFor()
  const sent = await change({ model: 'demo', effort: 'medium', serviceTier: null })
  check(
    'W20-231',
    sent && ids.length === 1,
    '仅在合成目标自行取消待办、恢复资格且用户明确点击后，复核并交付本地模型和强度，不附带权限',
  )
  check(
    'W20-245',
    sent && s.writesOnly().length === 1,
    '按打开窗口时的初始档位比较，重选原模型后保留显式 null，不凭后续外部变化省略清除意图',
  )
}
async function tiers() {
  const { model, choice, fast, activate, effort } = s
  await settings(s, model, 'Enter', 'fixture-next')
  assert.ok((await speed(false)) && (await effort.inputValue()) === 'medium')
  await activate(fast)
  assert.ok(await speed(true))
  await choice.selectOption('demo-next')
  assert.ok(await speed(true))
  const sent = await change({ model: 'demo-next', effort: 'medium', serviceTier: 'FaSt' })
  check('W20-158', sent && ids.length === 2, '目录以混合大小写声明多个可匹配 ID，使用首个原始 ID')
  check(
    'W20-171',
    sent && s.writesOnly().length === 2,
    '由支持 PrIoRiTy 的模型切换到另一模型，已开启的 Fast 转换为后者的 FaSt',
  )
  await settings(s, model, 'Enter', 'fixture-next')
  assert.ok(await speed(true))
  await choice.selectOption('limited')
  assert.ok((await speed(false)) && (await fast.isDisabled()) && (await effort.inputValue()) === '')
  check(
    'W20-172',
    (await change({ model: 'limited', serviceTier: null })) && ids.length === 3,
    '从非空快速档切到不支持快速档的模型，明确提交 null，不传未选的推理强度',
  )
}
async function run(page, writes, activate) {
  await attach(s, page, writes, activate)
  await settings(s, s.model, 'Enter')
  if (mode === 'python') {
    await external()
    await pending()
    await tiers()
  } else
    check(
      'FE8.Rust.pending.blocked',
      (await s.profile.isDisabled()) && (await s.choice.isDisabled()) && (await s.apply.isDisabled()),
      '模型和权限目录均占位，跳过仅可在有候选项时验证的待办和外部变更',
    )
  check(
    'FE8.pending.count',
    !expected && ids.length === (mode === 'python' ? 3 : 0) && s.writesOnly().length === ids.length,
    '全程没有批准请求或启动回合，只允许预定模型设置。合成目标按实际帧数核对',
  )
}
await pair(() => fixture(narrow, run, guard))
