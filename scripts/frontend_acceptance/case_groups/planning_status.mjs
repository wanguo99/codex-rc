import { check } from './check.mjs'

const button = (p, name) => p.getByRole('button', { name, exact: true })
const value = (p, name) => p.getByText(name, { exact: true })
const model = (p, name) => button(p, '模型与权限：' + name)
const effort = (p, name) => button(p, '推理强度：' + name)
const live = (p) => p.locator('.session-status-bar')
async function geometry(group) {
  const { assertStatusTextAlignment } = await import('../../run/frontend/tests/status-geometry.mjs')
  await assertStatusTextAlignment(group)
  return group.evaluate((e) => {
    const prop = (q, k) => getComputedStyle(e.querySelector(q))[k]
    return [
      prop('.model-control', 'flexShrink'),
      prop('.model-control', 'textOverflow'),
      prop('.status-row', 'gap'),
      getComputedStyle(e).paddingBottom,
      prop('.status-row-secondary', 'flexWrap'),
    ]
  })
}
export async function fields(p, group, patch, thread) {
  const primary = 'W20-004',
    reasoning = 'W20-005',
    context = 'W20-006',
    branch = 'W20-007',
    title = 'W20-008',
    connected = 'W20-009',
    permissions = 'W20-012',
    hint = 'W20-013',
    layout = 'W20-029'
  const visible = value(group, 'Git demo')
  check(
    context,
    [await value(group, '上下文 64%').isVisible(), await group.locator('.context-control').innerText()],
    [true, '上下文 64%'],
  )
  check(
    branch,
    [await visible.isVisible(), await group.locator('.status-row-secondary').getByText('Git demo').count()],
    [true, 1],
  )
  check(title, await visible.getAttribute('title'), 'demo')
  check(
    connected,
    [await value(group, '已连接').isVisible(), await value(group, '连接不可用').count()],
    [true, 0],
  )
  const profile = button(group, '权限 workspace，选择权限模式')
  check(permissions, [await profile.isEnabled(), await profile.innerText()], [true, '权限 workspace ▾'])
  await profile.hover()
  check(hint, await profile.getAttribute('title'), '权限 workspace')
  check(layout, await geometry(group), ['2', 'ellipsis', '6px', '2px', 'wrap'])
  await patch(p, { thread: { ...thread, model: '  model-a  ', reasoningEffort: ' high ' } })
  check(
    primary,
    [await model(group, 'model-a').isEnabled(), await model(group, 'model-a').innerText()],
    [true, 'model-a ▾'],
  )
  check(
    reasoning,
    [await effort(group, 'high').isEnabled(), await effort(group, 'high').innerText()],
    [true, 'high ▾'],
  )
}
export async function missing(group) {
  const primary = 'W20-004',
    reasoning = 'W20-005',
    context = 'W20-006',
    branch = 'W20-007',
    permissions = 'W20-012'
  check(
    primary,
    [await model(group, '模型未知').innerText(), await model(group, '模型未知').isDisabled()],
    ['模型未知 ▾', true],
  )
  check(
    reasoning,
    [await effort(group, '默认').innerText(), await effort(group, '默认').isDisabled()],
    ['默认 ▾', true],
  )
  check(context, await group.locator('.context-control').innerText(), '上下文 —')
  check(branch, await group.getByText(/^Git /).count(), 0)
  check(permissions, await button(group, '权限 未知，选择权限模式').isDisabled(), true)
}
export async function toggle(p, key, control, secondary, open) {
  const id = {
    click: ['W20-021', 'W20-025'],
    tap: ['W20-022', 'W20-026'],
    Enter: [null, 'W20-027'],
    Space: ['W20-024', null],
  }[key][open ? 0 : 1]
  if (!id) return
  check(
    id,
    [
      await control.getAttribute('aria-expanded'),
      await control.getAttribute('aria-controls'),
      await secondary.isVisible(),
      await p.locator('.status-row-primary').isVisible(),
      await secondary.evaluate((el) => getComputedStyle(el).flexWrap),
    ],
    [String(open), await secondary.getAttribute('id'), open, true, 'wrap'],
  )
}
export async function switching(states, workbench) {
  const selected = 'W20-050',
    archived = 'W20-051',
    scope = 'W20-001'
  check(selected, [states[1], states[3], states[5], states[7]], [true, true, true, true])
  check(archived, [states[1], states[2], states[5], states[6]], [true, true, true, true])
  await workbench(async ({ page: p, open, a, created, controls, settingsWrites, statusFilter }) => {
    const bar = live(p)
    check(scope, [await bar.count(), settingsWrites], [0, []])
    const held = Promise.withResolvers()
    const route = async (r) => {
      await held.promise
      await r.fallback()
    }
    const path = '**/targets/east/threads/shared/control'
    await p.route(path, route)
    controls.controlStatusOverride = { model: '控制模型', reasoningEffort: 'low' }
    try {
      await open()
      await model(bar, 'fixture-model').waitFor()
      check(
        scope,
        [await effort(bar, '默认').isVisible(), await model(bar, '控制模型').count(), settingsWrites],
        [true, 0, []],
      )
    } finally {
      held.resolve()
    }
    await model(bar, '控制模型').waitFor()
    check(
      scope,
      [await effort(bar, 'low').isVisible(), await model(bar, 'fixture-model').count(), settingsWrites],
      [true, 0, []],
    )
    await p.unroute(path, route)
    const old = await bar.elementHandle()
    controls.controlStatusOverride = undefined
    await open('项目 B')
    await model(bar, '模型未知').waitFor()
    check(
      scope,
      [await old.evaluate((e) => e.isConnected), await model(bar, '控制模型').count(), settingsWrites],
      [false, 0, []],
    )
    created.push({
      target: 'east',
      archived: true,
      thread: { ...a, id: 'archived-demo', title: '历史演示', status: 'notLoaded', attached: false },
    })
    await statusFilter.selectOption('archived')
    await open('历史演示')
    check(scope, [await bar.count(), settingsWrites], [0, []])
  })
}
