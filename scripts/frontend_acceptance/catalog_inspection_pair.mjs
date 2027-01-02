// Never authorize a mutation beyond login. Do not press either delete confirmation.
import {
  api,
  button,
  check,
  fixture,
  login,
  mode,
  narrow,
  origin,
  pair,
  password,
} from './registry_fixture.mjs'
import { sessionFilter } from '../../frontend/tests/session-filter.mjs'
const query = (r) => new URL(r.url()).searchParams
async function run(page, writes, activate, requireCurrent = false) {
  const rust = mode === 'rust' && !requireCurrent
  const row = (title) =>
    page.locator('.thread-entry').filter({ has: page.getByText('alpha ' + title, { exact: true }) })
  const dialog = (name) => page.getByRole('dialog', { name, exact: true })
  const form = dialog('永久删除会话')
  const menu = dialog('会话管理')
  const region = form.getByRole('region', { name: '会话占用检查' })
  const initial = button(form, '检查占用'),
    retry = button(form, '复查占用'),
    direct = button(form, '确认删除')
  const next = button(form, '核对删除范围'),
    back = button(form, '返回选择')
  const final = button(form, '确认删除主会话及 2 个侧聊')
  const boxes = region.getByRole('checkbox')
  const checked = region.locator('input[type=checkbox]:checked')
  const rows = region.getByRole('listitem')
  const calls = []
  page.on('request', (q) => {
    if (q.url().includes('/delete-diagnostics?')) calls.push(q)
  })
  const start = page.waitForResponse(api + 'targets'),
    live = page.waitForResponse((r) => r.url().endsWith('/active-threads'))
  await page.goto(origin)
  const { deviceId } = await login(page, 'admin', password, activate)
  const target = (await (await start).json()).items[0]
  const { epoch } = await (await live).json()
  const base = api + 'targets/' + encodeURIComponent(target.id)
  const id = await row('history').getAttribute('data-thread-id')
  const activeId = await row('current').getAttribute('data-thread-id')
  async function inspect(subject, archived, recheck = false) {
    const path = base + '/threads/' + encodeURIComponent(subject) + '/delete-diagnostics?'
    const count = calls.length
    const wait = page.waitForResponse((r) => r.url().startsWith(path))
    wait.catch(() => {})
    await activate(recheck ? retry : initial)
    const r = await wait,
      data = await r.json()
    const scoped =
      r.ok() &&
      calls.length === count + 1 &&
      r.request().method() === 'GET' &&
      r.request().headers()['x-rc-device'] === deviceId &&
      query(r).get('archived') === String(archived) &&
      query(r).get('epoch') === epoch &&
      data.targetId === target.id &&
      data.threadId === subject &&
      data.epoch === epoch &&
      writes.length === 1
    await retry.waitFor()
    return { r, data, scoped }
  }
  await activate(row('history').locator('.row-more'))
  await activate(row('history').locator('.quick-delete'))
  await direct.waitFor()
  const untouched =
    !calls.length && !(await retry.count()) && !(await region.count()) && (await initial.isEnabled())
  const { r, data, scoped } = await inspect(id, false)
  if (rust) await region.getByRole('alert').filter({ hasText: '检查失败' }).waitFor()
  else await rows.first().waitFor()
  check(
    'W10-104',
    untouched &&
      scoped &&
      !(await initial.count()) &&
      !(await direct.count()) &&
      (await retry.isEnabled()) &&
      (!rust ||
        (r.headers()['x-rc-stub'] === 'true' &&
          data.reason === 'unverifiable' &&
          data.activeReferenceCount === null &&
          !(await boxes.count()))),
    rust
      ? '主动检查后 Rust H087 占位，界面拒绝空占用结论并隐藏确认，只能复查或取消'
      : '只有主动检查才按当前普通行读取占用，展开诊断并撤下直接确认',
  )
  async function label(item, kind, status) {
    const el = rows.filter({ has: page.getByText(item.threadId, { exact: true }) })
    const text = await el.innerText()
    return !!item.title && text.includes(item.title) && text.includes(kind + ' · ' + status)
  }
  if (!rust) {
    const fork = data.items.find((it) => it.relation === 'fork'),
      child = data.items.find((it) => it.relation === 'descendant')
    check(
      'W10-110',
      fork.threadId === activeId && fork.status === 'active' && (await label(fork, '分支会话', '运行中')),
      '已加载的分支会话显示原名称、会话号、分支标志和运行状态',
    )
    check(
      'W10-111',
      child.threadId !== activeId && child.status === 'active' && (await label(child, '派生会话', '运行中')),
      '原生派生查询返回的另一会话独立显示会话号、标题、派生标志和运行状态',
    )
    check(
      'W10-112',
      data.activeReferenceCount === 2 &&
        data.reason === 'active_references' &&
        data.items.length === 2 &&
        (await region.getByText(/已核验活跃引用：2 个/).isVisible()) &&
        !(await boxes.count()) &&
        !(await next.count()),
      '原生查询与已加载引用各有一项，按核验数量展示阻挡并禁止纳入或确认',
    )
    check(
      'W10-118',
      (await region.getByText('请等待任务结束并退出相关会话后复查。', { exact: true }).isVisible()) &&
        writes.length === 1,
      '运行中依赖提示等任务结束并退出后复查，没有中断或删除',
    )
  }
  await activate(button(form, '取消'))
  await form.waitFor({ state: 'detached' })
  const list = page.waitForResponse(
    (res) => res.url().startsWith(base + '/threads?') && query(res).get('archived') === 'true',
  )
  await sessionFilter(page, 'status').selectOption('archived')
  const response = await list
  if (rust) {
    const result = await response.json()
    await page.locator('.thread-list').getByText('alpha · 会话暂不可用', { exact: true }).waitFor()
    check(
      'FE4.inspect.archive.blocked',
      response.status() === 422 &&
        result.code === 'NOT_IMPLEMENTED' &&
        result.phase === 'before_dispatch' &&
        calls.length === 1 &&
        writes.length === 1,
      'Rust H080 拒绝归档读取，未借用原普通行检查归档',
    )
    return
  }
  const archive = row('archived')
  const aid = await archive.getAttribute('data-thread-id')
  await activate(archive.locator('.thread-row'))
  await activate(button(page, '当前会话更多操作'))
  const actions = menu.getByRole('region', { name: '全部操作', exact: true })
  await button(actions, '置顶会话').waitFor()
  const more = button(actions, '展开全部操作')
  if (await more.isVisible()) await activate(more)
  await activate(button(actions, '永久删除'))
  await direct.waitFor()
  const first = await inspect(aid, true)
  await boxes.first().waitFor()
  const info = first.data,
    ids = info.items.map((it) => it.threadId)
  check(
    narrow ? 'W10-269' : 'FE4.inspect.archived',
    first.scoped && aid !== id && calls.length === 2 && !(await direct.count()) && (await retry.isEnabled()),
    '从归档会话菜单主动检查，使用原目标、代次与归档标记读取诊断，未提交删除',
  )
  check(
    'W10-109',
    ids.length === 2 &&
      new Set(ids).size === 2 &&
      (await Promise.all(info.items.map((it) => label(it, '终端侧聊', '未加载')))).every(Boolean),
    '两项各自显示标题、原生号、侧聊关系和未加载状态',
  )
  check(
    'W10-121',
    info.reason === 'attached_dependency' &&
      info.activeReferenceCount === 0 &&
      !info.truncated &&
      info.items.every(
        (it) => it.relation === 'attached' && it.status === 'notLoaded' && it.canInclude && it.persistent,
      ) &&
      (await region.getByText(/逐一勾选全部侧聊/).isVisible()) &&
      (await boxes.count()) === 2 &&
      (await next.isDisabled()),
    '仅在完整诊断、零活跃引用且两项均可纳入时展示逐项选择，默认禁止复核',
  )
  await activate(boxes.first())
  check(
    narrow ? 'W10-272' : 'W10-123',
    (await checked.count()) === 1 &&
      (await checked.inputValue()) === ids[0] &&
      (await next.isDisabled()) &&
      writes.length === 1,
    '仅纳入选择项原号，未选全时禁用继续复核',
  )
  await activate(boxes.last())
  await activate(boxes.first())
  check(
    narrow ? 'W10-273' : 'W10-124',
    (await checked.count()) === 1 &&
      (await checked.inputValue()) === ids[1] &&
      (await next.isDisabled()) &&
      writes.length === 1,
    '全选后撤销第一项，保留另一原号并锁定复核',
  )
  await activate(boxes.first())
  await activate(next)
  await final.waitFor()
  check(
    narrow ? 'W10-274' : 'W10-125',
    !(await boxes.count()) &&
      (await region
        .getByRole('alert')
        .filter({ hasText: /2 个终端侧聊，无法撤销/ })
        .isVisible()) &&
      (await rows.count()) === 2 &&
      (await rows.allTextContents()).every((t, i) => t.includes(ids[i])) &&
      writes.length === 1,
    '按诊断原序进入只读清单，核对数量和不可撤销警告，没有点击最终确认',
  )
  await activate(back)
  check(
    narrow ? 'W10-275' : 'W10-126',
    (await checked.count()) === 2 &&
      (await next.isEnabled()) &&
      !(await final.count()) &&
      writes.length === 1,
    '返回选择保留两项原勾选，允许调整',
  )
  await activate(next)
  const refreshed = await inspect(aid, true, true)
  await boxes.first().waitFor()
  check(
    narrow ? 'W10-270' : 'FE4.inspect.rechecked',
    refreshed.scoped &&
      refreshed.r.url() === first.r.url() &&
      refreshed.data.items.length === 2 &&
      refreshed.data.items.every((it, i) => it.threadId === ids[i]) &&
      !(await checked.count()) &&
      (await next.isDisabled()) &&
      !(await final.count()) &&
      calls.length === 3,
    '再次按相同归档范围读取，清除旧勾选和最终确认，不沿用上一轮同意',
  )
  await activate(button(form, '取消'))
  await form.waitFor({ state: 'detached' })
  check(
    'FE4.inspect.readonly',
    writes.length === 1 && calls.length === 3,
    '全程仅登录和读取，禁止任何删除、重放、审批或原生任务',
  )
}
if (process.argv[1] === import.meta.filename) await pair(() => fixture(narrow, run))
export { run }
