import { narrow, button, field, fixture, pair, check } from './registry_fixture.mjs'
import { journal, base, selected, permit, open, firstText, message, matches } from './delivery_fixture.mjs'
// The response to one synthetic turn is intentionally inconclusive. Only
// this message and its empty-body review may be written to the target.
let op
function allow(req) {
  return (
    (op &&
      req.url() === base + '/operations/' + op + '/review' &&
      req.method() === 'POST' &&
      JSON.stringify(req.postDataJSON()) === '{}') ||
    (permit(req) &&
      (req.method() !== 'POST' ||
        (req.url() === selected + '/messages' && req.postDataJSON().text === firstText)))
  )
}
async function run(page, _writes, activate) {
  const ctx = await open(page, activate)
  await ctx.input.fill(firstText)
  const delivery = page.waitForResponse(selected + '/messages')
  await activate(ctx.send)
  const response = await delivery
  const record = await response.json()
  op = ctx.writes[0].operationId
  const same = (data, reviewed = false) =>
    matches(data, op, 'message', 'unknown') && data.reviewed === reviewed
  check(
    'FE6.receipt',
    response.ok() && message(ctx.writes[0], firstText, null) && same(record),
    '合成发送后原生结果缺失，服务返回同编号的结果未知',
  )
  const menu = button(page, '核对上次操作')
  await menu.waitFor()
  const blocked = page.locator('.composer [role="status"]').filter({ has: menu })
  check(
    'W21-003',
    (await blocked.innerText()).includes('操作结果待核对') && (await ctx.send.count()) === 0,
    '未决消息显示待核对且未开启新发送',
  )
  check(
    'W21-004',
    (await journal(page, op)) && (await blocked.locator('.receipt-id').textContent()) === op,
    '只显示当前会话本地保存的未决编号',
  )
  const dialog = page.getByRole('dialog', { name: '会话操作记录', exact: true })
  const only = field(dialog, '仅当前会话')
  const state = field(dialog, '操作状态')
  const row = dialog.locator('.operation-history-item')
  const input = field(dialog, '操作 ID')
  const thread = record.threadId
  const path = base + '/operations/' + op
  const history = base + '/operation-history'
  let pages = 0
  page.on('request', (req) => {
    if (req.url().startsWith(history)) pages++
  })
  const visibleThread = () => row.getByText(thread, { exact: true }).isVisible()
  const waitForRow = () => row.getByText(op, { exact: true }).waitFor()
  const empty = dialog.getByText('暂无操作记录。', { exact: true })
  async function readList(trigger, status = '', local = true, reviewed = false) {
    const list = page.waitForResponse((r) => r.url().startsWith(history))
    await trigger()
    const res = await list
    const query = new URL(res.url()).searchParams
    const expected = new URLSearchParams()
    if (local) expected.set('threadId', thread)
    if (status) expected.set('state', status)
    const data = await res.json()
    const show = !status || status === 'unknown'
    if (show) await waitForRow()
    else await empty.waitFor()
    return (
      res.ok() &&
      res.request().method() === 'GET' &&
      query.toString() === expected.toString() &&
      data.nextCursor === null &&
      data.items.length === Number(show) &&
      (!show || same(data.items[0], reviewed)) &&
      (await row.count()) === Number(show) &&
      (await only.isChecked()) === local &&
      (await state.inputValue()) === status
    )
  }
  const control = page.waitForResponse(selected + '/control')
  const initial = await readList(() => activate(menu))
  const snapshot = await (await control).json()
  check(
    'W21-006',
    initial && snapshot.thread.id === thread && snapshot.targetId === record.targetId,
    '未知记录入口读取原设备及会话记录并重读控制',
  )
  check(
    'W21-011',
    initial &&
      (await field(dialog, '操作记录连接').inputValue()) === record.targetId &&
      !(await visibleThread()),
    '会话操作记录默认仅当前会话，首屏只有原编号',
  )
  check(
    'W21-037',
    (await row.getByText('发送消息', { exact: true }).isVisible()) && ctx.writes.length === 1,
    '按真实动作显示发送消息，查看不再次发送',
  )
  check(
    'W21-057',
    await dialog.getByText(/结果未知的操作会阻止同一会话的后续操作/).isVisible(),
    '提示先在原终端核实',
  )
  const select = (s) => readList(() => state.selectOption(s), s)
  check('W21-016', await select('submitting'), '仅提交中，响应与界面均为空')
  check('W21-028', (await empty.isVisible()) && (await row.count()) === 0, '没有匹配记录时显示空状态')
  check('W21-017', await select('awaiting_confirmation'), '仅等待确认，无匹配项')
  check('W21-018', await select('confirmed'), '仅已确认，无匹配项')
  check('W21-019', await select('rejected'), '仅已拒绝，无匹配项')
  check('W21-020', (await select('unknown')) && !(await empty.isVisible()), '仅结果未知，恢复原记录')
  check('W21-015', await select(''), '清除状态后读取会话范围首页')
  check(
    'W21-021',
    (await readList(() => activate(only), '', false)) && (await visibleThread()),
    '移除会话筛选并展示原会话号',
  )
  check(
    'W21-022',
    (await readList(() => activate(only))) && !(await visibleThread()),
    '恢复会话筛选并隐藏会话号',
  )
  const refresh = button(dialog, '刷新操作记录')
  check('W21-023', await readList(() => activate(refresh)), '刷新当前会话未筛选首页')
  const search = button(dialog, '按 ID 查询')
  const back = button(dialog, '返回列表')
  // A compact spelling distinguishes manual lookup from automatic journal
  // reads, which always use the original hyphenated ID.
  const compact = op.replaceAll('-', '').toUpperCase()
  const exact = base + '/operations/' + compact
  const exactCount = () => ctx.receipts.filter((id) => id === compact).length
  async function readExact(trigger, local) {
    const before = pages
    const count = exactCount()
    const found = page.waitForResponse(exact)
    await trigger()
    const res = await found
    await waitForRow()
    return (
      res.ok() &&
      res.request().method() === 'GET' &&
      same(await res.json()) &&
      pages === before &&
      exactCount() === count + 1 &&
      (await back.isVisible()) &&
      (await visibleThread()) !== local &&
      (await row.count()) === 1 &&
      !(await button(dialog, '加载更多操作').count())
    )
  }
  const disabled = await search.isDisabled()
  await input.fill('not-an-id')
  await activate(search)
  check(
    'W21-052',
    disabled &&
      !(await input.evaluate((el) => el.validity.valid)) &&
      !(await back.count()) &&
      exactCount() === 0,
    '空值禁用，非法格式留在列表',
  )
  await input.fill(compact)
  check(
    'W21-051',
    await input.evaluate((el) => el.maxLength === 36 && el.validity.valid),
    '操作号长度限制 36，支持 32 位大写十六进制',
  )
  check(
    'W21-053',
    await readExact(() => activate(search), true),
    '按钮查紧凑编号，精确读取原回执，不附筛选或分页',
  )
  const repeated = exactCount()
  await activate(search)
  await page.evaluate(() => new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r))))
  check(
    'W21-055',
    exactCount() === repeated && (await readExact(() => activate(refresh), true)),
    '重复原查询不触发读取，显式刷新按编号读取一次',
  )
  check(
    'W21-146',
    await readExact(() => state.selectOption('rejected'), true),
    '切换到已拒绝，按原编号重读且仍显示未知记录',
  )
  check('W21-148', await readExact(() => activate(only), false), '移除会话范围，按原编号重读，显示会话号')
  check('W21-147', await readExact(() => activate(only), true), '恢复会话范围，按原编号重读，隐藏会话号')
  check(
    'W21-056',
    (await readList(() => activate(back), 'rejected')) &&
      (await input.inputValue()) === '' &&
      !(await back.count()),
    '退出精确查询，恢复已拒绝及仅当前会话的空首页',
  )
  await input.fill(compact)
  check('W21-054', await readExact(() => input.press('Enter'), true), '回车读取原操作，忽略已拒绝筛选')
  const review = button(dialog, '已在原终端核对')
  const mark = path + '/review'
  let reviews = 0
  page.on('request', (req) => {
    if (req.method() === 'POST' && req.url() === mark) reviews++
  })
  let prompted = false
  page.once('dialog', async (d) => {
    prompted =
      d.type() === 'confirm' && d.message().includes('原终端') && d.message().includes('不会再次提交')
    await d.dismiss()
  })
  await activate(review)
  check('W21-058', prompted && (await review.isEnabled()), '原动作仍未知，确认框明确要求核实原终端且不会重做')
  check(
    'W21-059',
    reviews === 0 &&
      (await row.getByText('结果未知', { exact: true }).isVisible()) &&
      (await journal(page, op)),
    '取消后不登记人工核对，保持原记录和核对编号',
  )
  const pending = page.waitForRequest(mark)
  const hold = Promise.withResolvers()
  const refreshed = []
  page.on('response', (res) => {
    if (res.ok() && [selected + '/control', base + '/active-threads'].includes(res.url())) refreshed.push(res)
  })
  await page.route(mark, async (route) => {
    if (!allow(route.request())) return route.abort()
    await hold.promise
    refreshed.length = 0
    await route.continue()
  })
  page.once('dialog', (d) => d.accept())
  const count = pages
  const fresh = page.waitForResponse(path)
  const answer = page.waitForResponse(mark)
  try {
    await activate(review)
    await pending
    const latest = await fresh
    await dialog.locator('button:disabled').filter({ hasText: '已在原终端核对' }).waitFor()
    await page.keyboard.press('Escape')
    check(
      'W21-061',
      latest.ok() &&
        same(await latest.json()) &&
        (await dialog.isVisible()) &&
        (await Promise.all(
          [button(dialog, '关闭操作记录'), input, refresh, state, only, search, back, review].map((el) =>
            el.isDisabled(),
          ),
        ).then((v) => v.every(Boolean))),
      '按原编号复查后暂缓核对写入，关闭、输入、筛选、刷新及重复核对锁定，Escape 不退出',
    )
  } finally {
    hold.resolve()
  }
  const answerResponse = await answer
  const result = await answerResponse.json()
  const updated = row.getByText('结果未知 · 已人工核对', { exact: true })
  await updated.waitFor()
  async function reread(url) {
    const res = refreshed.find((r) => r.url() === url) ?? (await page.waitForResponse(url))
    return res.json()
  }
  const latest = await reread(selected + '/control')
  const active = await reread(base + '/active-threads')
  check(
    'W21-060',
    answerResponse.ok() &&
      same(result, true) &&
      latest.thread.id === thread &&
      latest.targetId === record.targetId &&
      active.targetId === record.targetId &&
      active.loadedIds.includes(thread) &&
      reviews === 1 &&
      pages === count &&
      ctx.writes.length === 1 &&
      !(await journal(page, op)) &&
      !(await review.count()),
    '按原编号仅写一次人工核对，原位保留未知状态，清除未决编号，不重载整页或重放发送',
  )
  check(
    'W21-030',
    (await updated.isVisible()) &&
      (await row.getByText(op, { exact: true }).isVisible()) &&
      (await row.getByText('发送消息', { exact: true }).isVisible()),
    '原操作号、发送动作与人工核对标志同列展示',
  )
  const reopened = await readList(() => activate(back), 'rejected')
  const persisted = await readList(() => state.selectOption('unknown'), 'unknown', true, true)
  check(
    'FE6.review',
    reopened &&
      persisted &&
      (await updated.isVisible()) &&
      !(await review.count()) &&
      ctx.writes.length === 1,
    '按未知状态重新查询服务，人工核对标志保留且不可重复核对',
  )
  await activate(button(dialog, '关闭操作记录'))
  await dialog.waitFor({ state: 'detached' })
  await ctx.input.fill('new unsent draft')
  await ctx.send.waitFor()
  check(
    'FE6.resume',
    ctx.writes.length === 1 && !(await menu.count()) && reviews === 1,
    '核对后解除后续输入阻塞，未发送新草稿',
  )
}
await pair(() => fixture(narrow, run, allow))
