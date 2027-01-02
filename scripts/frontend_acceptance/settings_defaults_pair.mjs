import assert from 'node:assert/strict'
import { once } from 'node:events'
import { createConnection } from 'node:net'
import { api, mode, narrow, fixture, pair, check } from './registry_fixture.mjs'
import { attach, permit, closeSettings } from './status_controls_pair.mjs'
const socketPath = process.env.RC_PLAN_FIXTURE_SOCKET
delete process.env.RC_PLAN_FIXTURE_SOCKET
const s = {}
const ids = []
let expected
async function restore() {
  assert.ok(socketPath?.endsWith('/plan.sock'))
  const socket = createConnection(socketPath)
  try {
    const done = once(socket, 'data', { signal: AbortSignal.timeout(8000) })
    socket.write('defaults\n')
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
async function open(model, effort) {
  const { page, strip, path, activate, choice, settings } = s
  const label = '模型与权限：' + (model || '模型未知')
  await strip.getByRole('button', { name: label, exact: true }).waitFor()
  await strip.getByRole('button', { name: '推理强度：' + (effort || '默认'), exact: true }).waitFor()
  const [models, profiles] = await Promise.all([
    page.waitForResponse(path + '/models'),
    page.waitForResponse(path + '/permission-profiles'),
    activate(s.model),
  ])
  await settings.waitFor()
  await settings.getByText('读取原生配置…', { exact: true }).waitFor({ state: 'detached' })
  assert.ok([models, profiles].every((r) => r.ok() && r.request().method() === 'GET'))
  const catalog = await models.json()
  if (mode === 'rust') {
    check(
      'FE8.Rust.defaults.blocked',
      [models, profiles].every((r) => r.headers()['x-rc-stub'] === 'true') &&
        !catalog.items.length &&
        !(await profiles.json()).items.length &&
        (await choice.isDisabled()) &&
        (await s.effort.isDisabled()) &&
        (await s.apply.isDisabled()) &&
        (await s.applyPolicy.isDisabled()) &&
        !s.writesOnly().length,
      'Rust 两份占位目录无真实选项，禁用应用，未触发设置变更',
    )
    return
  }
  assert.equal(await choice.inputValue(), model)
  assert.equal(await s.effort.inputValue(), effort)
  assert.equal((await profiles.json()).current, 'fixture-current')
  return catalog.items
}
async function placeholder(label = '默认') {
  const selected = s.effort.locator('option:checked')
  return (await selected.textContent()).trim() === label && (await selected.isDisabled())
}
async function run(page, writes, activate) {
  await attach(s, page, writes, activate)
  const { choice, effort, fast, upper, apply } = s
  const initial = await open('', '')
  if (mode === 'python') {
    check(
      'W20-143',
      initial.length === 3 &&
        (await choice.isEnabled()) &&
        (await choice.inputValue()) === '' &&
        (await choice.locator('option:checked').textContent()).trim() === '请选择模型' &&
        (await apply.isDisabled()),
      '有可用模型时不代选第一项，无初始模型显示空值占位，不能应用',
    )
  }
  assert.ok(await closeSettings(s, s.model, () => activate(upper)))
  if (mode === 'rust') return
  await restore()
  const [demo, , limited] = await open('demo', '')
  assert.ok(
    !demo.serviceTiers &&
      demo.defaultReasoningEffort === 'low' &&
      (await speed(true)) &&
      (await fast.isEnabled()),
  )
  await activate(fast)
  check(
    'W20-170',
    (await speed(false)) && (await fast.isDisabled()) && (await apply.isEnabled()) && !s.writesOnly().length,
    '当前 priority 档位已不在目录，允许主动关闭且关闭后不能重新开启，尚未写入',
  )
  check(
    'W20-153',
    (await effort.isEnabled()) &&
      (await effort.inputValue()) === '' &&
      (await placeholder()) &&
      (await change({ model: 'demo', serviceTier: null })),
    '初始强度为空，禁选默认占位，未隐式采用模型建议值，清除旧档位时仍未发送 effort',
  )
  await open('demo', '')
  assert.ok((await speed(false)) && (await fast.isDisabled()))
  await choice.selectOption('limited')
  check(
    'W20-152',
    !limited.supportedReasoningEfforts &&
      (await effort.isDisabled()) &&
      (await placeholder()) &&
      (await change({ model: 'limited' })),
    '无推理能力列表的候选禁用推理选择，仅提交模型，未发送 effort',
  )
  await open('limited', '')
  await choice.selectOption('demo')
  await effort.selectOption('high')
  assert.ok(await change({ model: 'demo', effort: 'high' }))
  const [, alternate] = await open('demo', 'high')
  await choice.selectOption('demo-next')
  assert.ok((await placeholder()) && (await change({ model: 'demo-next' })))
  await open('demo-next', 'high')
  assert.ok((await effort.isEnabled()) && (await placeholder('high（当前值，目录未提供）')))
  await effort.selectOption('low')
  check(
    'W20-154',
    alternate.supportedReasoningEfforts.length === 1 &&
      alternate.supportedReasoningEfforts[0].reasoningEffort === 'low' &&
      (await effort.inputValue()) === 'low' &&
      (await change({ model: 'demo-next', effort: 'low' })) &&
      ids.length === 5 &&
      s.writesOnly().length === 5,
    '切换模型时未提交不支持的强度，重新打开保留目标报告的失效原值，用户明确选择受支持的 low 后才写入',
  )
}
await pair(() => fixture(narrow, run, guard))
