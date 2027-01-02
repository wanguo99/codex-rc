// Observe a true session details GET and pause only the delivery of its refresh response.
import { button, check, fixture, narrow, pair } from './registry_fixture.mjs'
import { reader, exact, dialog, rust, selectActive } from './plan_fixture.mjs'
const focused = (locator) => locator.evaluate((el) => el === document.activeElement)
async function run(page, writes, activate) {
  const { path, raw, target, epoch, deviceId, requests } = await selectActive(page, activate)
  const endpoint = path + '/details'
  const menu = dialog(page, '会话管理')
  const actions = menu.getByRole('region', { name: '全部操作', exact: true })
  const more = button(page, '当前会话更多操作')
  const details = dialog(page, '会话详情')
  const close = button(details, '关闭会话详情')
  const refresh = button(details, '刷新')
  const goal = button(details, '目标/子会话')
  const calls = () => requests.filter((r) => r.url().startsWith(endpoint))
  const loading = () => refresh.isDisabled()
  const enabled = () => details.locator('.extra-heading button:enabled').waitFor()
  const read = async (res) => {
    const data = await res.json()
    return {
      data,
      valid:
        res.ok() &&
        res.request().method() === 'GET' &&
        res.request().headers()['x-rc-device'] === deviceId &&
        data.targetId === target &&
        data.threadId === raw &&
        data.epoch === epoch &&
        data.thread?.id === raw &&
        data.thread.attached,
    }
  }
  const loaded = async (data, n) =>
    rust
      ? data.goal === null &&
        data.children === null &&
        (await exact(details, '部分详情在当前后台不可用。').isVisible())
      : data.goal.goal.objective === '合成目标 ' + n &&
        data.children.items.length === 1 &&
        data.children.items[0].parentId === raw &&
        (await exact(details, '合成目标 ' + n).isVisible()) &&
        (await exact(details, '↳ 合成子项').isVisible())
  async function open(key, n) {
    await activate(more)
    await actions.locator('.menu-action').first().waitFor()
    const expand = button(actions, '展开全部操作')
    if (!narrow && (await expand.isVisible())) await activate(expand)
    const trigger = button(actions, '会话详情')
    const [response] = await Promise.all([
      page.waitForResponse(endpoint),
      key ? trigger.press(key) : activate(trigger),
    ])
    await enabled()
    const { valid, data } = await read(response)
    const title = await details.locator('.dialog-body > strong').innerText()
    const identity = await details.locator('.dialog-body > p').innerText()
    const shown =
      title === 'alpha current' &&
      identity === 'alpha · /workspace' &&
      (await focused(close)) &&
      (await goal.getAttribute('aria-pressed')) === 'true' &&
      !(await menu.count())
    const current = valid && calls().length === n && (await loaded(data, n))
    if (key === 'Space') {
      await activate(close)
      await details.waitFor({ state: 'detached' })
      check(
        'W12-258',
        shown && current && (await focused(more)),
        '空格切至会话详情，焦点先落关闭按钮，关闭后回到当前会话菜单入口',
      )
      return
    }
    check(
      key ? 'W12-041' : narrow ? 'W12-279' : 'W12-040',
      shown && (!narrow || !(await expand.count())),
      (key || (narrow ? '点按' : '点击')) +
        ' 从全部操作进入详情。检查目标、目录、标题、默认页签和焦点，只保留一个弹窗',
    )
    if (!key)
      check(
        'W12-042',
        current,
        '首次读取按目标、会话、设备与代次校验。未提供目标或子会话时明确提示部分不可用',
      )
    else check('FE5.reopened', current, '重新进入只取当前详情，沿用原会话并更新结果')
    return data
  }
  const first = await open(null, 1)
  if (rust) {
    check(
      'W12-047',
      first.goal === null &&
        first.children === null &&
        (await exact(details, '部分详情在当前后台不可用。').isVisible()),
      'Rust H088 当前仅提供会话摘要，明确显示部分不可用',
    )
    check(
      'W12-049',
      (await exact(details, '未报告任务目标').isVisible()) && !(await details.locator('.goal-card').count()),
      '目标能力未提供时保留缺省说明，不推断实际目标为空',
    )
    check(
      'W12-050',
      (await exact(details, '无可见子会话').isVisible()) && !(await details.locator('.child-row').count()),
      '未提供子关系列表时仅显示缺省说明，不读取子会话',
    )
  } else {
    await activate(button(details, '概览'))
    await activate(goal)
    check(
      'W12-045',
      (await loaded(first, 1)) &&
        (await exact(details, 'active · 13 Token / 40').isVisible()) &&
        (await exact(details, 'worker · idle').isVisible()) &&
        calls().length === 1,
      '切回目标分区保留正文、状态、用量和预算，仅列可见子项的标题、角色和状态，切页不再发请求',
    )
  }
  const gate = Promise.withResolvers()
  const release = Promise.withResolvers()
  await page.route(
    endpoint,
    async (route) => {
      const res = await route.fetch({ maxRedirects: 0 })
      gate.resolve()
      await release.promise
      await route.fulfill({ response: res })
    },
    { times: 1 },
  )
  const update = page.waitForResponse(endpoint)
  await activate(refresh)
  await gate.promise
  const retained = rust
    ? (await exact(details, '未报告任务目标').isVisible()) &&
      (await exact(details, '无可见子会话').isVisible()) &&
      !(await details.locator('.goal-card,.child-row').count())
    : await loaded(first, 1)
  const blocked = (await loading()) && calls().length === 2 && retained
  release.resolve()
  const second = await read(await update)
  await enabled()
  check(
    'W12-046',
    blocked && second.valid && (await loaded(second.data, 2)) && calls().length === 2,
    '手动刷新只读取当前会话，真实响应待交付期间禁用入口并保留旧投影，完成后重新启用',
  )
  await activate(close)
  await details.waitFor({ state: 'detached' })
  if (!narrow) {
    await open('Enter', 3)
    await activate(close)
    await details.waitFor({ state: 'detached' })
    await open('Space', 4)
  }
  check(
    'FE5.details.readonly',
    calls().length === (narrow ? 2 : 4) &&
      !writes.some((u) => u.startsWith(path + '/') && !u.startsWith(path + '/reading?')),
    '未派发任务、未读取子会话正文，H088 次数与明确入口一致',
  )
}
await pair(() => fixture(narrow, run, reader.permit))
