import { button, field, check } from './registry_fixture.mjs'
import { goalOK, task, goals, exact, commitGoal, version, ids } from './task_fixture_pair.mjs'

const long = '😀'.repeat(4000) + '末'
const maximum = '第一步\n' + '正文'.repeat(14996) + '验收完成'
const inline = '字'.repeat(4000)
const replace = '合成重拟'.repeat(1100)
const final = '合成短目标'
await task(async (page, activate) => {
  const result = await goals(page, activate)
  if (!goalOK) return
  const { view, goal: initial } = result
  const click = (name) => activate(button(view, name))
  const input = field(view, '目标内容')
  const commit = (name, fields) => commitGoal(page, activate, button(view, name), fields)
  if (process.env.RC_TASK_SCENARIO === 'unbound') {
    const warning = view.getByText(/目标附件暂时无法读取/)
    await warning.waitFor()
    check(
      'W19-220',
      initial.goal.attachment === 'unavailable' &&
        initial.goal.objective === '' &&
        !(await view.locator('.task-text').count()) &&
        !(await view.getByText(/\.codex|attachments/).count()),
      '合成端有文件但没有当前账号的目标回执，H088 隐去引用及正文，视图提示不可读',
    )
    const unavailable = view.getByRole('button', { name: /编辑目标|重新制定目标|恢复目标/ })
    check(
      'W19-221',
      initial.goal.status === 'active' &&
        !(await unavailable.count()) &&
        (await button(view, '暂停目标').isEnabled()) &&
        (await button(view, '清除目标').isEnabled()),
      '不可读的激活目标只能暂停或清除',
    )
    await click('暂停目标')
    const paused = await commit('确认暂停目标', { change: 'pause', ...version(initial.goal) })
    await exact(view, '已暂停').waitFor()
    check(
      'W19-222',
      paused.goal.attachment === 'unavailable' &&
        paused.goal.status === 'paused' &&
        !(await unavailable.count()) &&
        !(await button(view, '暂停目标').count()) &&
        (await button(view, '清除目标').isEnabled()),
      '暂停后移除编辑、暂停和恢复操作，只能明确清除目标',
    )
    await click('清除目标')
    const cleared = await commit('确认清除目标', { change: 'clear', ...version(paused.goal) })
    check('FE8.unbound', !cleared.goal && ids.length === 2, '清除目标后仍未读取未授权的合成文件')
    return
  }
  await click('创建目标')
  await input.fill(maximum + '尾')
  await exact(view, '30001 / 30000').waitFor()
  check(
    'FE8.attachment.limit',
    initial.attachmentSupported &&
      (await button(view, '仅创建目标').isDisabled()) &&
      (await button(view, '创建并开始').isDisabled()) &&
      (await input.inputValue()) === maximum + '尾' &&
      !ids.length,
    '超长保留原文，两个提交入口均禁用且无提交',
  )
  await input.fill(' ' + long + ' ')
  await view.getByText(/将保存到目标设备的 Codex 附件目录/).waitFor()
  const created = await commit('仅创建目标', {
    change: 'create',
    creationMode: 'paused',
    objective: long,
    useAttachment: true,
  })
  await exact(view, '预期结果 · 附件全文').waitFor()
  check(
    'W19-265',
    created.goal.attachment === 'file' && created.goal.objective === long && created.goal.status === 'paused',
    '4001 字符目标明确提交附件标志并暂停创建，文件全部保存在合成原生端内存',
  )
  await click('展开完整目标')
  check(
    'W19-219',
    (await view.locator('.task-text').textContent()) === long && (await button(view, '收起目标').isVisible()),
    '通过回执核对后展开完整目标，展示字符与上传文本相同',
  )
  await click('编辑目标')
  await input.fill(maximum)
  await exact(view, '30000 / 30000').waitFor()
  const edited = await commit('确认编辑目标', {
    change: 'edit',
    ...version(created.goal),
    objective: maximum,
    useAttachment: true,
  })
  await button(view, '编辑目标').waitFor()
  await click('编辑目标')
  check(
    'W19-266',
    edited.goal.objective === maximum &&
      edited.goal.attachment === 'file' &&
      (await input.inputValue()) === maximum,
    '替换为 30000 字符附件，重新编辑取得完整原文',
  )
  await input.fill(inline)
  const short = await commit('确认编辑目标', { change: 'edit', ...version(edited.goal), objective: inline })
  await exact(view, '预期结果').waitFor()
  check(
    'W19-267',
    short.goal.objective === inline && !short.goal.attachment && short.goal.status === 'paused',
    '回到 4000 字符边界后省去附件标志，更新为内联目标',
  )
  await click('恢复目标')
  const resumed = await commit('确认恢复目标', { change: 'resume', ...version(short.goal) })
  await click('重新制定目标')
  await input.fill(replace)
  const replaced = await commit('确认替换目标', {
    change: 'edit',
    ...version(resumed.goal),
    objective: replace,
    useAttachment: true,
    replaceIfIdle: true,
  })
  await exact(view, '预期结果 · 附件全文').waitFor()
  check(
    'W19-580',
    replaced.goal.objective === replace &&
      replaced.goal.status === 'active' &&
      replaced.goal.attachment === 'file',
    '空闲激活目标按修订重拟长附件，既声明附件又声明空闲替换，重读匹配全文',
  )
  await click('重新制定目标')
  await input.fill(final)
  const last = await commit('确认替换目标', {
    change: 'edit',
    ...version(replaced.goal),
    objective: final,
    replaceIfIdle: true,
  })
  await exact(view, final).waitFor()
  check(
    'W19-579',
    !last.goal.attachment &&
      last.goal.objective === final &&
      last.goal.status === 'active' &&
      ids.length === 6,
    '核对已保存的长附件后重拟短目标，不再带附件标志，当前目标为内联正文',
  )
})
