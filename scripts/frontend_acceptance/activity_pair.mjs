// Only a synthetic record exists. The browser is never allowed to send commands or approvals.
import {
  api,
  mode,
  narrow,
  password,
  origin,
  login,
  fixture,
  pair,
  check,
  button,
} from './registry_fixture.mjs'
import { readerAccess } from './reader_fixture.mjs'
const { select, permit } = readerAccess()
async function run(page, _writes, activate, requireActivity = false) {
  const selections = []
  page.on('websocket', (socket) =>
    socket.on('framesent', ({ payload }) => {
      const frame = JSON.parse(payload)
      if (frame.type === 'transcript.subscribe') selections.push(frame)
    }),
  )
  const initial = page.waitForResponse(api + 'targets')
  await page.goto(origin)
  await login(page, 'admin', password, activate)
  const target = (await (await initial).json()).items[0]
  const base = api + 'targets/' + encodeURIComponent(target.id)
  const row = page.locator('.thread-entry').filter({ has: page.getByText('alpha current', { exact: true }) })
  await row.waitFor()
  const id = await row.getAttribute('data-thread-id')
  const path = select(base, id)
  const activity = path + '/turns/synthetic-turn/activity?'
  const output = path + '/items/observation?'
  const pending = base + '/pending'
  const calls = []
  page.on('request', (req) => {
    if (req.url().startsWith(activity) || req.url().startsWith(output) || req.url() === pending)
      calls.push(req)
  })
  const reads = (prefix) => calls.filter((r) => r.url().startsWith(prefix))
  const first = page.waitForResponse((r) => r.url().startsWith(path + '/transcript?'))
  await activate(row)
  const data = await (await first).json()
  const toggle = page.getByRole('switch', { name: '实时执行记录' })
  await toggle.waitFor()
  const panel = page.locator('.chat .turn-activity.activity-body-inline')
  check(
    'W14-002',
    data.threadId === id &&
      data.targetId === target.id &&
      data.turns[0].id === 'synthetic-turn' &&
      (await toggle.getAttribute('aria-checked')) === 'false' &&
      !(await panel.count()) &&
      !reads(activity).length &&
      !reads(output).length &&
      !selections.some((s) => s.activity),
    '默认关闭执行面板，未读取 H109 和 H094，也未订阅执行更新',
  )
  const result = page.waitForResponse((r) => r.url().startsWith(activity))
  await activate(toggle)
  const reply = await result
  const body = await reply.json()
  await panel.waitFor()
  const expected = new URLSearchParams({ limit: '30', archived: 'false' })
  check(
    narrow ? 'W14-004' : 'W14-003',
    (await toggle.getAttribute('aria-checked')) === 'true' &&
      reply.url() === activity + expected &&
      reply.request().method() === 'GET' &&
      reads(activity).length === 1,
    '显式打开后仅为当前会话最新轮次请求 30 条非归档记录，不带游标',
  )
  const scoped = (s) =>
    s?.scope?.target === target.id && s.scope.threadId === id && s.scope.epoch === data.epoch
  const opened = selections.at(-1)
  check(
    'W14-014',
    scoped(opened) && opened.activity === true && selections.filter((s) => s.activity).length === 1,
    '同一工作台连接更新原会话订阅，执行标志仅开启一次',
  )

  if (mode === 'rust' && !requireActivity) {
    const error = panel.getByRole('alert')
    await error.waitFor()
    check(
      'W14-034',
      reply.status() === 422 &&
        body.code === 'NOT_IMPLEMENTED' &&
        !(await panel.locator('.tool-item').count()) &&
        !reads(output).length &&
        reads(activity).length === 1,
      'H109 明确拒绝，未创建虚假执行条目或补读输出',
    )
    check(
      'W14-041',
      (await error.innerText()).includes('未实现') &&
        (await button(panel, '重试').isEnabled()) &&
        !(await panel.getByText('本轮暂无可用执行记录。').count()),
      '明确错误保留手动重试，拒绝不当作空数据',
    )
  } else {
    const record = panel.locator('.tool-item')
    const expectedText = 'line\n'.repeat(6000) + 'final line'
    const out = record.locator('.tool-content > pre').last()
    await out.filter({ hasText: 'final line' }).waitFor()
    check(
      'W14-034',
      reply.ok() &&
        body.items.length === 1 &&
        body.items[0].id === 'observation' &&
        body.items[0].truncatedOutput &&
        body.nextCursor === null &&
        reads(activity).length === 1 &&
        calls.slice(calls.indexOf(reply.request()) + 1).some((r) => r.url() === pending),
      '首屏仅取当前轮次一页并核对待处理，保留输出截断标志',
    )
    const pages = reads(output)
    check(
      'W14-062',
      pages.length === 2 &&
        pages.every(
          (r, i) =>
            r.method() === 'GET' &&
            r.url() ===
              output +
                new URLSearchParams({
                  turnId: 'synthetic-turn',
                  archived: 'false',
                  field: 'output',
                  offset: String(30000 * i),
                }) &&
            calls
              .slice(calls.indexOf(r) + 1, pages[i + 1] ? calls.indexOf(pages[i + 1]) : undefined)
              .some((q) => q.url() === pending),
        ) &&
        (await out.textContent()) === expectedText,
      '执行输出分别从 0、30000 补读，逐页核对 H070，合并正文无截断或重复',
    )
    check(
      'W14-079',
      (await record.count()) === 1 &&
        (await record.locator('.tool-type').innerText()) === '命令执行' &&
        (await record.locator('pre').allTextContents()).includes('synthetic activity'),
      '执行区域独立显示唯一合成记录和对应命令，未发起命令',
    )
    check(
      'W14-083',
      (await record.locator('.tool-state').innerText()) === '已完成',
      '已完成记录状态与合成原生条目一致',
    )
    check('W14-089', (await record.getByText('退出码 0', { exact: true }).count()) === 1, '保留零退出码')
    const open = button(record, '查看输出详情')
    await activate(open)
    const dialog = page.getByRole('dialog', { name: '输出详情' })
    await dialog.waitFor()
    check(
      'W14-129',
      (await dialog.locator('pre').textContent()) === expectedText && reads(output).length === 2,
      '实时面板查看输出详情，无额外请求',
    )
    await page.keyboard.press('Escape')
    await dialog.waitFor({ state: 'hidden' })
    check(
      'W14-139',
      (await toggle.getAttribute('aria-checked')) === 'true' && (await panel.isVisible()),
      '退出原生输出详情后仍留在当前执行面板',
    )
    check(
      'W14-140',
      await open.evaluate((el) => document.activeElement === el),
      '关闭详情后焦点归还当前查看按钮',
    )
  }
  await activate(toggle)
  await panel.waitFor({ state: 'detached' })
  const closed = selections.at(-1)
  check(
    narrow ? 'W14-008' : 'W14-007',
    (await toggle.getAttribute('aria-checked')) === 'false' &&
      reads(activity).length === 1 &&
      (await page.locator('.chat .message.agent').count()) === 1,
    '关闭后保留会话和正文，不重复请求执行列表',
  )
  check(
    'W14-012',
    scoped(closed) && !closed.activity && closed.subscription > opened.subscription,
    '更新订阅序号，继续只读原正文，结束执行订阅',
  )
  if (requireActivity) {
    const pages = await Promise.all(reads(output).map((r) => r.response()))
    check(
      'FE11.H109.activity',
      pages.length === 2 &&
        [reply, ...pages].every((r) => r.status() === 200 && r.headers()['x-rc-stub'] !== 'true'),
      'H109 与两次 H094 均返回非占位 200，服务与 UI 的内容、字段和偏移已核对',
    )
  }
}
export function activity() {
  return pair(() => fixture(narrow, (page, writes, activate) => run(page, writes, activate, true), permit))
}
if (process.argv[1] === import.meta.filename) await pair(() => fixture(narrow, run, permit))
