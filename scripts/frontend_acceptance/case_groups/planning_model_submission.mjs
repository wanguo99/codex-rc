import { check } from './check.mjs'
import { changeOnApply } from '../settings_change.mjs'

const reads = new WeakMap()
const methods = ['click', 'tap', 'Enter', 'Space']
const writes = (p) => p.evaluate(() => window.writes)
const button = (p, name) => p.getByRole('button', { name, exact: true })
const expected = { kind: 'permissions', permissions: 'limited' }
export async function toggle(p, key, fast, selected) {
  const id = (
    selected ? ['W20-162', 'W20-163', 'W20-164', 'W20-165'] : ['W20-166', 'W20-167', 'W20-168', 'W20-169']
  )[methods.indexOf(key)]
  check(
    id,
    [await fast.getAttribute('aria-checked'), await fast.innerText(), await writes(p)],
    [String(selected), 'Fast ' + (selected ? '开启' : '关闭'), []],
  )
}
export async function model(p, key, effort, closeEvents) {
  const id = ['W20-189', 'W20-190', 'W20-191', 'W20-192'][methods.indexOf(key)]
  const tier = 'W20-158',
    reason = 'W20-155'
  const commands = await writes(p)
  check(
    id,
    [commands, await closeEvents(p)],
    [[{ kind: 'settings', model: 'base', effort: 'high', serviceTier: 'PRIORITY' }], ['close']],
  )
  check(tier, [commands[0].serviceTier, commands.length], ['PRIORITY', 1])
  check(
    reason,
    [await effort.locator('option').allTextContents(), commands[0].effort],
    [['low', 'medium', 'high'], 'high'],
  )
}
export async function permission(p, key, closeEvents, setup, activate) {
  const index = methods.indexOf(key)
  const id = ['W20-193', 'W20-194', 'W20-195', 'W20-196'][index]
  const off = ['W20-166', 'W20-167', 'W20-168', 'W20-169'][index]
  const tier = 'W20-158'
  check(id, [await writes(p), await closeEvents(p)], [[expected], ['close']])
  const { fast, applyModel } = await setup(p, { thread: { serviceTier: 'priority' } })
  await activate(fast, key)
  check(off, [await fast.isChecked(), await writes(p)], [false, []])
  await activate(applyModel, key)
  check(
    off,
    [await writes(p), await closeEvents(p)],
    [[{ kind: 'settings', model: 'base', effort: 'medium', serviceTier: null }], ['close']],
  )
  if (key === 'click') {
    await setup(p, {
      items: [{ model: 'base', serviceTiers: [{ id: 'slow' }, { id: 'FaSt' }, { id: 'PRIORITY' }] }],
    })
    await fast.click()
    await applyModel.click()
    check(tier, await writes(p), [{ kind: 'settings', model: 'base', serviceTier: 'FaSt' }])
  }
}
export async function saving(p, fields, closeEvents, esc) {
  const id = esc ? 'W20-202' : 'W20-203'
  const { dialog, profile, applyProfile } = fields(p)
  check(
    id,
    [
      await dialog.isVisible(),
      await profile.inputValue(),
      await applyProfile.isDisabled(),
      await closeEvents(p),
      await writes(p),
    ],
    [true, 'limited', true, [], [expected]],
  )
}
export async function once(p, fields, closeEvents) {
  const id = 'W20-201'
  const { model, effort, profile, fast, applyProfile, applyModel, close, cancel } = fields(p)
  const disabled = await Promise.all(
    [model, effort, profile, fast, applyProfile, applyModel, close, cancel].map((el) => el.isDisabled()),
  )
  check(id, [disabled, await closeEvents(p), await writes(p)], [Array(8).fill(true), [], [expected]])
}
const base = '/api/v2/targets/east/threads/shared'
const settings = base + '/settings'
const control = base + '/control'
const operations = '/api/v2/targets/east/operations?threadId=shared'
const targets = '/api/v2/targets'
function tracked(request) {
  const path = new URL(request.url())
  return [request.method(), path.pathname + path.search]
}
export function record(p) {
  const sequence = []
  reads.set(p, sequence)
  p.on('request', (r) => sequence.push(tracked(r)))
}
const checked = (events) =>
  [control, operations, targets].map((path) =>
    events.some(([method, url]) => method === 'GET' && path === url),
  )
export async function done(p, dialog, writes, profile) {
  const id = profile ? 'W20-200' : 'W20-199',
    status = 'W20-204',
    model = 'W20-197'
  const [{ operationId, connectionEpoch, ...body }] = writes
  const routes = reads.get(p)
  const at = routes.findIndex(([method, url]) => method === 'PATCH' && url === settings)
  check(
    id,
    [
      at >= 0,
      connectionEpoch,
      /^[a-f0-9]{8}-(?:[a-f0-9]{4}-){3}[a-f0-9]{12}$/i.test(operationId),
      body,
      writes.length,
    ],
    [
      true,
      'east-epoch',
      true,
      profile ? { permissions: 'fixture-narrow' } : { model: 'fixture-model', effort: 'medium' },
      1,
    ],
  )
  if (!profile) {
    check(
      model,
      [checked(routes.slice(0, at)), routes.filter(([method]) => method === 'PATCH')],
      [[true, true, true], [['PATCH', settings]]],
    )
  }
  const label = profile ? '权限 fixture-narrow，选择权限模式' : '推理强度：medium'
  const hidden = p.getByRole('button', { name: label, exact: true, includeHidden: true })
  await hidden.waitFor({ state: 'attached' })
  check(
    status,
    [
      await dialog.count(),
      await hidden.count(),
      await button(p, '模型与权限：fixture-model').count(),
      routes.slice(at + 1).some(([m, path]) => m === 'GET' && path === control),
    ],
    [0, 1, 1, true],
  )
}
export async function prevented(workbench, fields) {
  const id = 'W20-197'
  await workbench(async ({ page: p, open, controls, settingsWrites }) => {
    await open()
    await button(p, '模型与权限：fixture-model').click()
    const { dialog, model, applyModel } = fields(p)
    await model.selectOption('fixture-next')
    record(p)
    await changeOnApply(p, applyModel, controls, { pendingUncertain: true })
    await applyModel.click()
    await dialog.getByText('会话状态已变化，请刷新后重新操作。').waitFor()
    check(
      id,
      [
        checked(reads.get(p)),
        await model.inputValue(),
        await applyModel.isDisabled(),
        settingsWrites,
        reads.get(p).filter(([m]) => m === 'PATCH'),
      ],
      [[true, true, true], 'fixture-next', true, [], []],
    )
  })
}
