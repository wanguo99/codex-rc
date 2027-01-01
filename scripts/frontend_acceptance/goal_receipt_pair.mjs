import { button, field, check } from './registry_fixture.mjs'
import { task, goalOK, allow, goals, ids, scope, version, exact } from './task_fixture_pair.mjs'

await task(async (page, activate) => {
  const initial = await goals(page, activate)
  if (!goalOK) return
  const { view } = initial
  const { target, id, path, base, epoch } = scope
  const url = path + '/goal'
  const detail = path + '/details?section=goal'
  const receipt = () => base + '/operations/' + ids.at(-1)
  const matches = (body, state) =>
    body.targetId === target &&
    body.threadId === id &&
    body.operationId === ids.at(-1) &&
    body.action === 'goal' &&
    body.state === state
  const input = field(view, '目标内容')
  const manual = button(view, '核对结果')
  const alert = view.getByRole('alert')
  const click = (name) => activate(button(view, name))
  const reviewing = view.getByText(/结果待核对/)
  async function dispatch(fields, label, state, lost = false) {
    allow(url, fields)
    if (lost)
      await page.evaluate((goal) => {
        const original = window.fetch
        window.fetch = async (...args) => {
          const response = await original(...args)
          if (response.url === goal && args[1]?.method === 'PATCH') {
            window.fetch = original
            await response.arrayBuffer()
            throw new TypeError('Synthetic lost reply')
          }
          return response
        }
      }, url)
    const [res, data] = await Promise.all([
      page.waitForResponse(url),
      lost ? null : page.waitForResponse(detail),
      click(label),
    ])
    const body = await res.json()
    check(
      'FE8.goal.' + fields.change + '.' + state,
      res.ok() && matches(body, state),
      '核实隔离服务对当前目标操作的真实回执，与浏览器接收结果分开',
    )
    if (lost) {
      await reviewing.waitFor()
      check(
        'W19-293.' + fields.change,
        (await view.locator('code').textContent()) === ids.at(-1) &&
          (await manual.isEnabled()) &&
          !(await input.count()),
        '提交已到服务端，浏览器丢失回包后展示原号核对入口并锁定编辑',
      )
      return
    }
    return current(data)
  }
  async function current(response) {
    const data = await response.json()
    check(
      'FE8.H088.receipt',
      response.ok() && data.targetId === target && data.threadId === id && data.epoch === epoch,
      '操作核对后重查原目标和会话',
    )
    return data.goal.goal
  }
  async function review(state) {
    const [r, details] = await Promise.all([
      page.waitForResponse(receipt()),
      page.waitForResponse(detail),
      activate(manual),
    ])
    const goal = await current(details)
    check(
      'FE8.H068.' + state,
      r.ok() && r.request().method() === 'GET' && matches(await r.json(), state) && !(await manual.count()),
      '仅使用原操作号回读同一目标回执，最终结果结束核对',
    )
    return goal
  }
  await click('创建目标')
  await input.fill('合成核对目标')
  await dispatch(
    { change: 'create', objective: '合成核对目标', creationMode: 'paused' },
    '仅创建目标',
    'confirmed',
    true,
  )
  for (const tag of ['W19-296', 'W19-297', 'W19-298']) {
    let verified = false
    await page.route(
      receipt(),
      async (route) => {
        const response = await route.fetch()
        const data = await response.json()
        verified = response.ok() && matches(data, 'confirmed')
        if (tag === 'W19-297') return route.fulfill({ status: 403, json: { detail: '合成结果读取失败' } })
        if (tag === 'W19-296') data.action = 'settings'
        else data.state = 'unknown'
        await route.fulfill({ response, json: data })
      },
      { times: 1 },
    )
    const [res] = await Promise.all([page.waitForResponse(receipt()), activate(manual)])
    await reviewing.waitFor()
    const text = tag === 'W19-296' ? '操作记录范围不匹配' : tag === 'W19-297' ? '合成结果读取失败' : null
    if (text) await alert.filter({ hasText: text }).waitFor()
    check(
      tag,
      verified &&
        res.request().method() === 'GET' &&
        ids.length === 1 &&
        (await manual.isEnabled()) &&
        !(await input.count()) &&
        (!text ? !(await alert.count()) : true),
      '服务已确认，受控交付' +
        (tag === 'W19-296'
          ? '错误动作并提示范围不匹配'
          : tag === 'W19-297'
            ? '读取失败并显示错误'
            : '结果仍未知') +
        '，保留核对并禁止重复提交',
    )
  }
  const first = await review('confirmed')
  await exact(view, '合成核对目标').waitFor()
  check(
    'W19-295',
    first.status === 'paused' &&
      first.objective === '合成核对目标' &&
      ids.length === 1 &&
      !(await input.count()),
    '真实核对成功，退出编辑且目标已保存，原创建只提交一次',
  )
  await click('编辑目标')
  await input.fill('合成编辑草稿')
  const other = await dispatch(
    { change: 'edit', objective: '合成编辑草稿', ...version(first) },
    '确认编辑目标',
    'rejected',
  )
  await activate(exact(view, '之前编辑的目标草稿'))
  check(
    'W19-300',
    other.updatedAt === first.updatedAt &&
      other.revision !== first.revision &&
      other.objective === '合成替代目标' &&
      (await view.locator('details[open] .task-text').textContent()) === '合成编辑草稿' &&
      !(await input.count()),
    '原目标同秒被替换，服务按修订拒绝编辑，旧输入转只读草稿',
  )
  await click('恢复目标')
  const latest = await dispatch({ change: 'resume', ...version(other) }, '确认恢复目标', 'rejected')
  await alert.filter({ hasText: '目标操作未执行' }).waitFor()
  check(
    'W19-301',
    latest.status === 'active' &&
      (await button(view, '暂停目标').isVisible()) &&
      !(await button(view, '确认恢复目标').count()) &&
      ids.length === 3,
    '合成端已自行恢复，旧恢复操作被拒，退出确认并展示新状态',
  )
  await click('重新制定目标')
  await input.fill('合成替换草稿')
  const replace = { change: 'edit', replaceIfIdle: true, objective: '合成替换草稿', ...version(latest) }
  const blocked = await dispatch(replace, '确认替换目标', 'rejected')
  await alert.filter({ hasText: '目标未保存' }).waitFor()
  check(
    'W19-581',
    blocked.revision === latest.revision &&
      (await input.inputValue()) === replace.objective &&
      (await button(view, '确认替换目标').isEnabled()) &&
      ids.length === 4,
    '合成队列非空拒绝重拟，同版目标保留替换草稿和原确认入口',
  )
  await dispatch(replace, '确认替换目标', 'rejected', true)
  const refused = await review('rejected')
  await alert.filter({ hasText: '目标未保存' }).waitFor()
  check(
    'W19-299',
    refused.revision === latest.revision &&
      (await input.inputValue()) === replace.objective &&
      ids.length === 5,
    '原号回读拒绝，同版目标保留草稿，无自动重提',
  )
  check(
    'W19-582',
    (await button(view, '确认编辑目标').isEnabled()) && !(await button(view, '确认替换目标').count()),
    '重拟拒绝经回执核对后复原为普通编辑',
  )
  await click('取消')
  await click('暂停目标')
  // H067 may settle a goal while the dialog stays open. Hold its genuine
  // response here so closing an unresolved dialog exercises the H068 owner.
  const release = Promise.withResolvers()
  const held = Promise.withResolvers()
  await page.route(base + '/operations?threadId=' + encodeURIComponent(id), async (route) => {
    if (ids.length !== 6) return route.continue()
    const response = await route.fetch()
    const data = await response.json()
    held.resolve(response.ok() && data.items.some((op) => matches(op, 'confirmed')))
    await release.promise
    await route.fulfill({ response })
  })
  let background
  try {
    await dispatch({ change: 'pause', ...version(refused) }, '确认暂停目标', 'confirmed', true)
    check(
      'FE8.receipt.held',
      await Promise.race([held.promise, page.waitForTimeout(8000).then(() => false)]),
      '最近操作含原号的确认值，在交付前暂缓列表，窗口仍在核对',
    )
    ;[background] = await Promise.all([page.waitForResponse(receipt()), click('关闭任务目标')])
    // Response headers can arrive before the body. Releasing the held list
    // can settle the same operation and cancel its pending single read.
    await background.body()
  } finally {
    release.resolve()
  }
  await view.waitFor({ state: 'detached' })
  check(
    'W19-312',
    background.ok() &&
      background.request().method() === 'GET' &&
      matches(await background.json(), 'confirmed') &&
      ids.length === 6,
    '关闭待核对窗口，后台只查询原 ID，未再次提交目标',
  )
})
