import assert from 'node:assert/strict'
import { narrow, button, check, pair, fixture } from './registry_fixture.mjs'
import { reader, exact, dialog, signal, rust, selectActive } from './plan_fixture.mjs'

async function run(page, writes, activate) {
  const { path, plan, goal, header, h088, requests, read } = await selectActive(page, activate)
  const more = button(page, '当前会话更多操作')
  const menu = dialog(page, '会话管理')
  const panel = dialog(page, '子智能体')
  const refresh = button(panel, '刷新')
  const entries = panel.locator('.agent-row')
  const empty = exact(
    panel,
    rust ? '当前后台无法提供子智能体信息。' : '暂无子智能体。分派任务后可查看状态和只读对话。',
  )
  const calls = () => requests.filter((q) => q.url().startsWith(h088)).map((q) => q.url().slice(h088.length))
  const assets = () => requests.filter((q) => /\/assets\/TaskProgress-[^/]+\.js$/.test(q.url()))
  const isolated = () =>
    !requests.some((q) => q.url().startsWith(path + '/children/')) &&
    !writes.some((u) => u.startsWith(path + '/') && !u.startsWith(path + '/reading?'))
  const leave = async (view, name) => {
    await activate(button(view, '关闭' + name))
    await view.waitFor({ state: 'detached' })
    if (await menu.isVisible()) {
      await page.keyboard.press('Escape')
      await menu.waitFor({ state: 'detached' })
    }
  }
  async function trigger(group, name) {
    if (!group) return header
    await activate(more)
    const parent = menu.getByRole('region', { name: group, exact: true })
    await parent.locator('.menu-action').first().waitFor()
    if (group === '全部操作' && (await button(parent, '展开全部操作').isVisible()))
      await activate(button(parent, '展开全部操作'))
    return button(parent, name)
  }
  function invoke(el, key) {
    if (!key) return activate(el)
    return el.press(key)
  }
  const first = await trigger('常用操作', '子智能体')
  const entered = await read('children', () => activate(first))
  await empty.waitFor()
  const inThread = async (view) => (await view.locator('.task-title p').innerText()) === 'alpha current'
  const childView = async (data) =>
    data.thread.attached &&
    !data.goal &&
    !data.plan &&
    (rust ? data.children === null : data.children.items.length === 0) &&
    (await empty.isVisible()) &&
    !(await page.locator('.session-menu-scrim').count()) &&
    (await inThread(panel)) &&
    isolated()
  check(
    narrow ? 'W19-015' : 'W19-012',
    (await childView(entered)) && calls().join() === 'children',
    '从常用操作只读 children。打开后没有底层菜单、子会话请求或命令',
  )
  check(
    'W19-045',
    (await childView(entered)) &&
      (await refresh.isEnabled()) &&
      (await panel.locator('.task-title h2').innerText()) === '子智能体',
    '外层和内嵌会话、目标、设备、代次与分区标题一致，刷新可用',
  )
  if (rust)
    check(
      'W19-077',
      entered.children === null && !(await panel.getByText(/暂无子智能体/).count()),
      'H088 未提供子关系，单列不支持提示，没有空列表误报',
    )
  else
    check(
      'W19-078',
      !entered.children.more && !(await entries.count()) && (await empty.isVisible()),
      'H088 确认列表为空后，说明分派任务后可查看状态和只读对话',
    )
  await leave(panel, '子智能体')
  const target = await trigger('常用操作', '任务目标')
  const second = await read('goal', () => activate(target))
  if (rust) await goal.getByText(/当前后台暂时无法提供目标信息/).waitFor()
  else await button(goal, '创建目标').waitFor()
  check(
    'W19-467',
    !second.children &&
      !(await panel.count()) &&
      (await inThread(goal)) &&
      assets().length === 1 &&
      calls().join() === 'children,goal' &&
      isolated(),
    '复用唯一任务模块，从子列表切到当前目标时仅重读 goal，不沿用子项',
  )
  await leave(goal, '任务目标')
  const third = await trigger('常用操作', '工作计划')
  await read('plan', () => activate(third))
  await exact(plan, '还没有方案').waitFor()
  check(
    'W19-468',
    !(await goal.count()) &&
      (await inThread(plan)) &&
      assets().length === 1 &&
      calls().join() === 'children,goal,plan' &&
      !requests.some((r) => r.url().includes('/plan-tool')) &&
      isolated(),
    '同页再次进入 plan 只取新分区，分包只加载一次，未预读账号设置',
  )
  await leave(plan, '工作计划')
  for (const key of narrow ? [''] : ['', 'Enter']) {
    const before = calls().length
    const current = await read('plan', () => invoke(header, key))
    await exact(plan, '还没有方案').waitFor()
    check(
      narrow ? 'W19-003' : key ? 'W19-004' : 'W19-002',
      current.thread.attached &&
        (await header.getAttribute('aria-expanded')) === 'true' &&
        calls().slice(before).join() === 'plan' &&
        (await inThread(plan)) &&
        !(await page.locator('.session-menu-scrim').count()) &&
        isolated(),
      '聊天标题栏' + (key || (narrow ? '点按' : '点击')) + '展开浮窗，标题栏报告已展开，只取一次工作计划',
    )
    await leave(plan, '工作计划')
    assert.equal(await header.getAttribute('aria-expanded'), 'false')
  }
  const routes = narrow
    ? [['全部操作', '', 'W19-516']]
    : [
        ['常用操作', 'Enter', 'W19-687'],
        ['常用操作', 'Space', 'W19-690'],
        ['全部操作', 'Enter', 'W19-681'],
        ['全部操作', 'Space', 'W19-684'],
        ['全部操作', '', 'W19-513'],
      ]
  for (const [index, [group, key, id]] of routes.entries()) {
    const before = calls().length
    const access = await trigger(group, '子智能体')
    const data = await read('children', () => invoke(access, key))
    await empty.waitFor()
    check(
      id,
      (await childView(data)) && calls().slice(before).join() === 'children',
      group + (key || (narrow ? '点按' : '点击')) + '仅查询子列表，管理菜单退出。没有自动读对话或写命令',
    )
    if (index < routes.length - 1) await leave(panel, '子智能体')
  }
  if (!rust) await signal('spawn')
  const before = calls().length
  const fresh = await read('children', () => activate(refresh))
  if (rust) {
    await empty.waitFor()
    check(
      'W19-048.unavailable',
      fresh.children === null &&
        (await empty.isVisible()) &&
        calls().slice(before).join() === 'children' &&
        isolated(),
      'Rust 单次刷新仍不提供子列表，保持不可用且不读对话',
    )
  } else {
    await panel.getByText('合成新增子项', { exact: true }).waitFor()
    check(
      'W19-048',
      fresh.children.items.length === 1 &&
        (await exact(panel, '1 个活跃').isVisible()) &&
        (await entries.count()) === 1 &&
        calls().slice(before).join() === 'children' &&
        isolated(),
      '新增一条可核验派生关系，手动刷新后空列表变为一个活跃子项',
    )
    check(
      'W19-079',
      fresh.children.more && (await exact(panel, '仅显示首批可核验记录。').isVisible()) && isolated(),
      '原生目录存在下一页。仅显示首批标记，不按游标继续查询',
    )
  }
}
await pair(() => fixture(narrow, run, reader.permit))
