import { narrow, button, check, pair, fixture } from './registry_fixture.mjs'
import { reader, exact, dialog, signal, rust as rustService, selectActive } from './plan_fixture.mjs'
async function run(page, writes, activate, requireCurrent = false) {
  const rust = rustService && !requireCurrent
  const { path, raw, requests, read, target, epoch, deviceId } = await selectActive(page, activate)
  await activate(button(page, '当前会话更多操作'))
  const menu = dialog(page, '会话管理')
  const common = menu.getByRole('region', { name: '常用操作', exact: true })
  const first = await read('children', () => activate(button(common, '子智能体')))
  const panel = dialog(page, '子智能体')
  const entry = panel.locator('.agent-row')
  const safe = () => !writes.some((u) => u.startsWith(path + '/') && !u.startsWith(path + '/reading?'))
  const reads = () => requests.filter((q) => q.url().startsWith(path + '/children/'))
  const refresh = button(panel, '刷新')
  if (rust) {
    const warning = exact(panel, '当前后台无法提供子智能体信息。')
    await warning.waitFor()
    const fresh = await read('children', () => activate(refresh))
    check(
      'W19-049.unavailable',
      first.children === null &&
        fresh.children === null &&
        (await warning.isVisible()) &&
        !(await entry.count()) &&
        !reads().length &&
        safe(),
      'Rust 的 H088 不提供子智能体。再次刷新仍无入口，不发 H084 或写请求',
    )
    return
  }
  await entry.waitFor()
  const child = first.children.items[0]
  const url =
    path + '/children/' + encodeURIComponent(child.id) + '/transcript?epoch=' + encodeURIComponent(epoch)
  const match = (r, d) =>
    r.ok() &&
    r.request().method() === 'GET' &&
    r.request().headers()['x-rc-device'] === deviceId &&
    d.epoch === epoch &&
    d.targetId === target &&
    d.threadId === child.id &&
    child.parentId === raw
  const [initial] = await Promise.all([page.waitForResponse(url), activate(entry)])
  const firstPage = await initial.json()
  const body = panel.locator('article .task-text')
  await body.last().waitFor()
  const names = panel.locator('article strong')
  const failure = exact(panel, 'synthetic failure')
  const latest = 'latest child answer\nsecond line'
  check(
    'W19-095',
    match(initial, firstPage) &&
      firstPage.turns.length === 1 &&
      (await body.count()) === 2 &&
      !!firstPage.nextCursor &&
      (await names.allTextContents()).join() === '用户,合成子项' &&
      (await body.first().textContent()) === 'latest child question' &&
      (await body.last().textContent()) === latest &&
      !(await panel.locator('textarea,input').count()) &&
      (await exact(panel, '只读对话').isVisible()) &&
      safe(),
    'H084 核对目标、父子关系、设备和代次。用户和子智能体署名分开，子项原有换行保留，不提供写入入口',
  )
  check(
    'W19-098',
    firstPage.turns[0].failureMessage === 'synthetic failure' &&
      (await failure.isVisible()) &&
      (await failure.evaluate(
        (e) =>
          e.previousElementSibling?.tagName === 'ARTICLE' &&
          e.parentElement.querySelectorAll('article').length === 2,
      )),
    '失败说明在同轮两条消息之后独立显示',
  )
  const older = button(panel, '加载更早消息')
  const [more] = await Promise.all([
    page.waitForResponse((r) => r.url().startsWith(url + '&')),
    activate(older),
  ])
  const prev = await more.json()
  await exact(panel, 'older child question').waitFor()
  check(
    'W19-099',
    match(more, prev) &&
      new URL(more.url()).searchParams.get('cursor') === firstPage.nextCursor &&
      prev.turns.map((t) => t.id).join() === 'older,latest' &&
      (await body.count()) === 4 &&
      (await body.first().textContent()) === 'older child question' &&
      (await body.last().textContent()) === latest &&
      !(await older.count()) &&
      (await failure.count()) === 1 &&
      safe(),
    '携带绑定父子和代次的游标读取早页，返回重叠的最新轮时只保留一份，较早轮排在前面',
  )
  await signal('new')
  const hold = Promise.withResolvers(),
    ready = Promise.withResolvers()
  await page.route(
    url,
    async (route) => {
      if (route.request().method() !== 'GET') return route.abort()
      const response = await route.fetch({ maxRedirects: 0 })
      ready.resolve()
      await hold.promise
      await route.fulfill({ response })
    },
    { times: 1 },
  )
  const refreshed = page.waitForResponse(url)
  await activate(refresh)
  await ready.promise
  const single = await refresh.isDisabled()
  hold.resolve()
  const r = await refreshed,
    d = await r.json()
  await exact(panel, 'updated child question').waitFor()
  check(
    'W19-049',
    single &&
      match(r, d) &&
      d.turns[0].id === 'updated' &&
      (await body.count()) === 2 &&
      (await body.last().textContent()) === 'updated child answer\nsecond line' &&
      !(await failure.count()) &&
      reads().length === 3 &&
      reads().at(-1).url() === url &&
      safe(),
    '已读早页后刷新原子项，禁用重复刷新，回到无游标的最新页，旧轮和失败提示已移除',
  )
  await signal('retire')
  const [removed] = await Promise.all([page.waitForResponse(url), activate(refresh)])
  await body.first().waitFor({ state: 'detached' })
  const back = button(panel, '返回子智能体')
  const fresh = await read('children', () => activate(back))
  await exact(panel, '暂无子智能体。分派任务后可查看状态和只读对话。').waitFor()
  check(
    'W19-101',
    [403, 404].includes(removed.status()) &&
      fresh.children.items.length === 0 &&
      !(await entry.count()) &&
      !(await body.count()) &&
      reads().length === 4 &&
      safe(),
    '原生派生关系解除后重读 H084 被拒。子对话正文清空，返回时重新读取 H088，未继续使用旧列表',
  )
}
export { run }
if (process.argv[1] === import.meta.filename) await pair(() => fixture(narrow, run, reader.permit))
