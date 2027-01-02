import { check } from './check.mjs'

const button = (p, name) => p.getByRole('button', { name, exact: true })
const text = (p, name) => p.getByText(name, { exact: true })
const input = (p) => p.getByLabel('目标内容', { exact: true })
const state = (p) => p.evaluate(() => window.scenario)
const statuses = {
  observed: '已收到新一轮启动事件。请在对话中查看执行结果。',
  sent: '已发送一次启动消息，请在对话中查看执行情况。',
  unknown: '启动消息结果待核对，请先查看操作记录，避免重复发送。',
  skipped: '未能确认仍可启动，已停止补发。请核对对话和目标状态。',
}
export async function choices(p, calls) {
  const id = 'W19-240'
  check(
    id,
    [
      await input(p).inputValue(),
      await button(p, '仅创建目标').isEnabled(),
      await button(p, '创建并开始').isEnabled(),
      await button(p, '确认创建目标').count(),
      calls.length,
    ],
    ['手动添加', true, true, 0, 0],
  )
}
export async function saved(p, calls, composer, commands, settings) {
  const id = 'W19-257'
  check(
    id,
    [
      calls.map((b) => [b.change, b.creationMode, !!b.operationId]),
      await text(p, '手动添加').count(),
      await composer.inputValue(),
      commands,
      settings,
    ],
    [[['create', 'paused', true]], 0, '保留我的聊天草稿', [], []],
  )
}
export async function form(p, name, opts) {
  const create = 'W19-225',
    resume = 'W19-228',
    clear = 'W19-229',
    write = 'W19-230',
    example = 'W19-234'
  if (name === '创建目标') {
    const field = input(p)
    const actions = opts.choices
      ? [button(p, '仅创建目标'), button(p, '创建并开始')]
      : [button(p, '确认创建目标')]
    check(
      create,
      [
        await field.inputValue(),
        await field.evaluate((el) => el.rows),
        await Promise.all(actions.map((el) => el.isDisabled())),
      ],
      ['', 5, actions.map(() => true)],
    )
    await button(p, '填入示例').tap()
    check(
      example,
      [await field.inputValue(), await button(p, '填入示例').isDisabled(), (await state(p)).writes],
      ['修复手机登录页。在 320 像素宽的屏幕上，输入框和登录按钮都要完整可见。', true, []],
    )
    await field.fill('需要修改的功能\n验收时逐项核对')
    check(
      write,
      [
        await field.inputValue(),
        await Promise.all(actions.map((el) => el.isEnabled())),
        (await state(p)).writes,
      ],
      ['需要修改的功能\n验收时逐项核对', actions.map(() => true), []],
    )
  }
  if (name === '恢复目标' || name === '清除目标') {
    const id = name === '恢复目标' ? resume : clear
    const explanation =
      name === '恢复目标'
        ? '恢复后，Codex 可能立即继续工作并消耗额度。'
        : '清除后保留对话记录，当前轮仍可能继续。再次使用需重新创建。'
    check(
      id,
      [
        await text(p, explanation).isVisible(),
        await button(p, '确认' + name).isEnabled(),
        (await state(p)).writes,
      ],
      [true, true, []],
    )
  }
}
export async function cancel(p, name, opts) {
  const ids = {
    创建目标: opts.choices ? 'W19-245' : 'W19-246',
    编辑目标: 'W19-247',
    暂停目标: 'W19-248',
    恢复目标: 'W19-249',
    清除目标: 'W19-250',
  }
  const id = ids[name]
  check(
    id,
    [
      await button(p, name).isVisible(),
      await p.locator('form').count(),
      (await state(p)).writes,
      await button(p, '取消').count(),
    ],
    [true, 0, [], 0],
  )
}
export async function implicit(p, patch, block) {
  const noSubmit = 'W19-241'
  const id = patch.status ? 'W19-243' : patch.modeRevision === null ? 'W19-244' : 'W19-242'
  const model = await state(p)
  check(noSubmit, [model.writes, model.goals, await input(p).inputValue()], [[], [], '手动添加'])
  check(
    id,
    [
      await button(p, '仅创建目标').isEnabled(),
      await button(p, '创建并开始').isDisabled(),
      await p.getByText(new RegExp(block)).isVisible(),
      model.writes,
    ],
    [true, true, true, []],
  )
}
export async function record(p) {
  await p.evaluate(() => {
    const control = window.props.adapter.readCommandControl
    window.requested = []
    window.props.adapter.readCommandControl = (scope, signal) => {
      window.requested.push([scope.target, scope.epoch, scope.threadId, signal.aborted])
      return control(scope, signal)
    }
  })
}
export async function preflight(p, opts, reason) {
  const checked = 'W19-251'
  const id = opts.ops
    ? 'W19-253'
    : opts.write === false || opts.preflight?.attached === false
      ? 'W19-254'
      : opts.preflight?.collaborationMode
        ? 'W19-256'
        : 'W19-255'
  const model = await state(p)
  check(
    checked,
    [await p.evaluate(() => window.requested), model.writes],
    [[['demo', 'e', 'shared', false]], []],
  )
  check(
    id,
    [
      await p
        .getByRole('alert')
        .filter({ hasText: new RegExp(reason) })
        .isVisible(),
      await input(p).inputValue(),
      model.writes,
      model.goals,
    ],
    [true, '手动添加', [], []],
  )
}
export async function original(p) {
  const id = 'W19-252'
  check(
    id,
    [await button(p, '核对结果').isEnabled(), await p.locator('code').innerText(), (await state(p)).writes],
    [true, 'prior', []],
  )
}
export async function rejected(p, lost) {
  const id = lost ? 'W19-297' : 'W19-296'
  const model = await state(p)
  check(
    id,
    [
      await p.getByRole('alert').innerText(),
      await button(p, '核对结果').isEnabled(),
      model.checks,
      model.writes,
    ],
    [lost ? '合成回执暂不可查' : '操作记录范围不匹配。', true, lost ? ['prior', 'prior'] : ['prior'], []],
  )
}
export async function retry(p, model) {
  const id = 'W19-301'
  check(
    id,
    [
      await p.getByText(/目标操作未执行/).isVisible(),
      await button(p, '核对结果').count(),
      await text(p, '保持原目标').isVisible(),
      model.writes,
      model.checks,
    ],
    [true, 0, true, [], ['prior', 'prior', 'prior']],
  )
}
export async function unknown(p, model) {
  const id = 'W19-293',
    unresolved = 'W19-298'
  check(
    id,
    [await p.locator('code').innerText(), model.writes.length, model.checks],
    ['synthetic', 1, ['synthetic']],
  )
  check(
    unresolved,
    [
      await button(p, '核对结果').isEnabled(),
      await button(p, '确认创建目标').count(),
      await p.getByText(/结果待核对/).isVisible(),
    ],
    [true, 0, true],
  )
}
export async function savedDraft(p, field, key, open) {
  const ids = {
    click: ['W19-304', 'W19-305'],
    tap: ['W19-306', 'W19-307'],
    Enter: ['W19-308', 'W19-309'],
    Space: ['W19-310', 'W19-311'],
  }
  const id = ids[key][open ? 0 : 1]
  const model = await state(p)
  check(
    id,
    [
      await field.isVisible(),
      await text(p, '之前编辑的目标草稿').isVisible(),
      await text(p, '同伴新目标').isVisible(),
      model.writes.length,
      model.refreshes.length,
    ],
    [open, true, true, 1, 2],
  )
}
export async function forbidden(p, patch, label) {
  const id = patch.goalRevision
    ? 'W19-269'
    : patch.proposalPending || patch.proposalRevision
      ? 'W19-270'
      : patch.collaborationMode === null
        ? 'W19-271'
        : patch.needsAttention
          ? 'W19-272'
          : 'W19-273'
  check(
    id,
    [
      await input(p).inputValue(),
      await p.getByText(new RegExp(label)).isVisible(),
      await button(p, '仅创建目标').isDisabled(),
      await button(p, '创建并开始').isDisabled(),
      (await state(p)).goals,
    ],
    ['我保存的目标修改', true, true, true, []],
  )
}
export async function blocked(p) {
  const id = 'W19-784'
  check(
    id,
    [
      await p.getByText(/暂时无法开始，请核对会话状态/).count(),
      await button(p, '仅创建目标').isDisabled(),
      await button(p, '创建并开始').isDisabled(),
      (await state(p)).goals,
    ],
    [1, true, true, []],
  )
}
export async function launch(p, kind) {
  const id = { observed: 'W19-286', sent: 'W19-287', skipped: 'W19-288', unknown: 'W19-289' }[kind]
  const model = await state(p)
  check(
    id,
    [
      await text(p, statuses[kind]).isVisible(),
      model.writes.map((w) => [w.change, w.creationMode]),
      model.goals,
    ],
    [true, [['create', 'start']], []],
  )
}
export async function manual(p, stage, create, initial) {
  const start = 'W19-258',
    once = 'W19-285',
    version = 'W19-264'
  for (const kind of ['observed', 'skipped', 'unknown']) {
    await stage(p, { choices: true, launch: kind })
    await create(p)
    await button(p, '创建并开始').click()
    await text(p, statuses[kind]).waitFor()
    const model = await state(p)
    check(
      start,
      [model.writes, model.goals, await p.locator('.task-status').innerText()],
      [[{ change: 'create', creationMode: 'start', objective: '手动添加' }], [], '已激活'],
    )
    check(once, [model.refreshes, model.writes.length, model.checks], [['goal', 'goal'], 1, []])
    await launch(p, kind)
  }
  for (const [action, status, label, next, id] of [
    ['pause', 'active', '暂停目标', 'paused', 'W19-261'],
    ['resume', 'paused', '恢复目标', 'active', 'W19-262'],
  ]) {
    await stage(p, { goal: { ...initial, status }, launch: action === 'resume' ? 'observed' : undefined })
    await button(p, label).click()
    await button(p, '确认' + label).click()
    const model = await state(p)
    check(version, model.writes, [
      { change: action, expectedUpdatedAt: 4, expectedRevision: initial.revision },
    ])
    check(
      id,
      [model.refreshes, await p.locator('.task-status').innerText(), model.writes.length],
      [['goal', 'goal'], next === 'active' ? '已激活' : '已暂停', 1],
    )
  }
}
