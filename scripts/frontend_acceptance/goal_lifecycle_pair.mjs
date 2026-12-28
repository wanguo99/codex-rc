import { button, field, check, narrow } from './registry_fixture.mjs'
import { scope, ids, goalOK, task, goals, exact, commitGoal, version } from './task_fixture_pair.mjs'

await task(async (page, activate) => {
  let legacy = false
  if (goalOK) {
    await page.route(
      scope.path + '/details?section=goal',
      async (route) => {
        const response = await route.fetch()
        const data = await response.json()
        legacy = response.ok() && data.goal.creationModes === true && data.goal.goal === null
        delete data.goal.creationModes
        await route.fulfill({ response, json: data })
      },
      { times: 1 },
    )
  }
  const result = await goals(page, activate)
  if (!goalOK) return
  const { view } = result
  const click = (name) => activate(button(view, name))
  const input = field(view, '目标内容')
  const commit = (name, fields) => commitGoal(page, activate, button(view, name), fields)
  await click('创建目标')
  await input.fill('本次取消的目标')
  const single = button(view, '确认创建目标')
  const offered = legacy && (await single.isEnabled()) && !(await button(view, '创建并开始').count())
  await click('取消')
  await button(view, '创建目标').waitFor()
  check(
    'W19-246',
    offered && !(await input.count()) && !(await single.count()) && !ids.length,
    '只从首次真实 H088 移除双选能力，取消单按钮创建后退出编辑且没有派发',
  )
  await click('创建目标')
  await input.fill('  合成早期目标  ')
  const created = await commit('确认创建目标', { change: 'create', objective: '合成早期目标' })
  await exact(view, '已激活').waitFor()
  check(
    'W19-259',
    legacy &&
      !created.receipt.goalStart &&
      created.goal.status === 'active' &&
      created.goal.objective === '合成早期目标' &&
      ids.length === 1,
    '仅第一次 H088 去除创建能力字段，兼容表单只发 create 和修整后的正文，服务端不补发启动',
  )
  await click('暂停目标')
  const paused = await commit('确认暂停目标', { change: 'pause', ...version(created.goal) })
  await exact(view, '已暂停').waitFor()
  check(
    'W19-261',
    paused.goal.status === 'paused' &&
      paused.goal.objective === created.goal.objective &&
      (await button(view, '恢复目标').isEnabled()),
    '已激活目标暂停后重读为暂停，正文未变，可显式恢复',
  )
  await click('编辑目标')
  const spaced = '  ' + paused.goal.objective + '  '
  await input.fill(spaced)
  const submit = button(view, '确认编辑目标')
  const stopped = await view.locator('form').evaluate(async (form) => {
    // Limit observation to this event and its microtasks. Later polling
    // neither constitutes a preflight nor supplies an assertion for one.
    const send = window.fetch
    let attempts = 0
    window.fetch = function (...args) {
      attempts++
      return send.apply(this, args)
    }
    try {
      const event = new Event('submit', { bubbles: true, cancelable: true })
      form.dispatchEvent(event)
      await Promise.resolve()
      return event.defaultPrevented && attempts === 0
    } finally {
      window.fetch = send
    }
  })
  check(
    'W19-770',
    stopped && (await input.inputValue()) === spaced && (await submit.isDisabled()) && ids.length === 2,
    '普通编辑只增加首尾空白，编辑框保留空白且禁用确认，触发表单也未发起预检或写入',
  )
  await input.fill('  合成编辑目标  ')
  const edited = await commit('确认编辑目标', {
    change: 'edit',
    objective: '合成编辑目标',
    ...version(paused.goal),
  })
  await exact(view, '合成编辑目标').waitFor()
  check(
    'W19-260',
    edited.goal.objective === '合成编辑目标' && edited.goal.status === 'paused' && !edited.receipt.goalStart,
    '普通编辑按原修订提交，正文修整，不携带空闲替换条件且不会启动目标',
  )
  await click('恢复目标')
  const resumed = await commit('确认恢复目标', { change: 'resume', ...version(edited.goal) })
  await exact(view, '已激活').waitFor()
  check(
    'W19-262',
    resumed.goal.status === 'active' &&
      resumed.goal.objective === edited.goal.objective &&
      (await button(view, '暂停目标').isEnabled()),
    '已暂停目标恢复为激活，重读后可暂停，未替换正文',
  )
  check(
    'W19-264',
    [created, paused, edited, resumed].every(({ goal }, i) => goal.updatedAt === 101 + i) &&
      new Set([created, paused, edited, resumed].map(({ goal }) => goal.revision)).size === 4,
    '各次变更都带原时间与修订，回读四个独立修订',
  )
  await click('重新制定目标')
  await input.fill('合成替换目标')
  const replaced = await commit('确认替换目标', {
    change: 'edit',
    objective: '合成替换目标',
    replaceIfIdle: true,
    ...version(resumed.goal),
  })
  await exact(view, '合成替换目标').waitFor()
  check(
    narrow ? 'W19-578' : 'W19-577',
    replaced.goal.status === 'active' &&
      replaced.goal.objective === '合成替换目标' &&
      replaced.control.status === 'idle' &&
      !replaced.control.activeTurnId &&
      !replaced.receipt.goalStart,
    '空闲激活目标替换正文时带 replaceIfIdle 和原版本，无启动消息',
  )
  await click('清除目标')
  const cleared = await commit('确认清除目标', { change: 'clear', ...version(replaced.goal) })
  await button(view, '创建目标').waitFor()
  check('FE8.goal.reset', !cleared.goal && ids.length === 6, '合成目标清除后确认空状态，仅六次显式写入')
})
