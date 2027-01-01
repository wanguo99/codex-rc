// The server commits the steer. Only that HTTP response is dropped.
import { mode, narrow, button, fixture, pair, check } from './registry_fixture.mjs'
import {
  base,
  selected,
  epoch,
  turn,
  firstText,
  lostText,
  permit,
  open,
  message,
  matches,
  journal,
} from './delivery_fixture.mjs'
const python = mode === 'python'
async function deliver(ctx) {
  const { page, input, activate, send, writes, stop, sent } = ctx
  let registered = false
  await page.route(
    selected + '/messages',
    async (route) => {
      if (!permit(route.request())) return route.abort()
      registered = await journal(page, route.request().postDataJSON().operationId)
      await route.continue()
    },
    { times: 1 },
  )
  await input.fill(firstText)
  const response = page.waitForResponse(selected + '/messages')
  await activate(send)
  const ack = await response
  const record = await ack.json()
  check(
    'W21-160',
    registered && writes.length === 1 && /^[0-9a-f-]{36}$/.test(writes[0].operationId),
    '发送前的本地核对记录只含操作定位字段，使用与请求相同的带连字符编号',
  )
  await stop.waitFor()
  await sent(1).waitFor()
  check(
    narrow ? 'W17-022' : 'W17-021',
    ack.ok() &&
      writes.length === 1 &&
      message(writes[0], firstText, null) &&
      matches(record, writes[0].operationId) &&
      (await input.inputValue()) === '' &&
      (await sent(1).count()) === 1,
    '明确发送一次，按空轮次和输入版本启动，原编号回执已确认，原生回显与停止入口可见',
  )
}
async function lost(ctx) {
  const { page, input, activate, send, writes, receipts, stop, sent } = ctx
  const url = selected + '/messages'
  const unblock = Promise.withResolvers()
  let committed,
    delayed = false,
    linked = false
  // Hold the parallel list read so the UI must query its own operation by ID.
  await page.route(
    (u) => u.href.startsWith(base + '/operations?'),
    async (route) => {
      if (delayed) await unblock.promise
      await route.fallback()
    },
  )
  await page.route(
    url,
    async (route) => {
      if (!permit(route.request())) return route.abort()
      linked = await journal(page, route.request().postDataJSON().operationId)
      const response = await route.fetch({ maxRedirects: 0, maxRetries: 0 })
      committed = await response.json()
      delayed = true
      await route.abort('failed')
    },
    { times: 1 },
  )
  try {
    await input.fill(lostText)
    const failed = page.waitForEvent('requestfailed', (r) => r.url() === url)
    await activate(send)
    await failed
    const data = writes[1]
    check(
      narrow ? 'W17-024' : 'W17-023',
      writes.length === 2 &&
        message(data, lostText, turn) &&
        data.operationId !== writes[0].operationId &&
        matches(committed, data.operationId),
      '同一活动轮次追加一次，服务端已确认后仅丢弃浏览器回包',
    )
    const read = page.waitForResponse(base + '/operations/' + data.operationId)
    await button(page, '核对操作').waitFor()
    check(
      'W21-162',
      linked && (await journal(page, data.operationId)) && data.connectionEpoch === epoch,
      '原编号先写入待核对日志，追加请求携带当前连接代次，丢包后仍可定位',
    )
    await input.fill('retained draft')
    const answer = await read
    const record = await answer.json()
    delayed = false
    unblock.resolve()
    await button(page, '核对操作').waitFor({ state: 'hidden' })
    await sent(2).waitFor()
    await stop.waitFor()
    check(
      'W17-078',
      answer.ok() &&
        answer.request().method() === 'GET' &&
        matches(record, data.operationId) &&
        receipts.length === 1 &&
        receipts[0] === data.operationId &&
        !(await journal(page, data.operationId)) &&
        writes.length === 2 &&
        (await page.locator('.message.user').count()) === 2 &&
        (await input.inputValue()) === 'retained draft' &&
        (await stop.isVisible()),
      '未确认时出现核对入口，只按原 ID 读取，未重发，原位回显且下一条草稿仍在',
    )
  } finally {
    delayed = false
    unblock.resolve()
  }
}
async function interrupt(ctx) {
  const { page, input, stop, activate, writes, receipts } = ctx
  await activate(stop)
  const dialog = page.getByRole('dialog', { name: '停止当前任务？' })
  await dialog.locator('button:focus').filter({ hasText: '取消' }).waitFor()
  check(
    narrow ? 'W17-171' : 'W17-170',
    writes.length === 2 && (await dialog.isVisible()),
    '打开确认，焦点在取消，没有提前中断',
  )
  const confirm = button(dialog, '确认停止')
  // Two activations in one event turn, even if Vue unmounts the button on the next tick.
  await confirm.evaluate((el) => {
    window.confirmCount = 0
    el.addEventListener('click', () => {
      if (++window.confirmCount === 1) el.click()
    })
  })
  const result = page.waitForResponse(selected + '/interrupt')
  await activate(confirm)
  await dialog.waitFor({ state: 'detached' })
  const answer = await result
  const body = await answer.json()
  if (python) await page.locator('.composer-stop').waitFor({ state: 'hidden' })
  else await page.getByText(/Rust 试用版暂未实现此功能/).waitFor()
  const data = writes[2]
  check(
    'W17-210',
    (await page.evaluate(() => window.confirmCount)) === 2 &&
      writes.length === 3 &&
      data.expectedTurnId === turn &&
      data.connectionEpoch === epoch,
    '同一事件轮内确认两次，只有一个携带原轮次的中断请求',
  )
  check(
    narrow ? 'W17-207' : 'W17-206',
    writes.length === 3 &&
      data.expectedTurnId === turn &&
      data.connectionEpoch === epoch &&
      new Set(writes.map((v) => v.operationId)).size === 3 &&
      (await input.inputValue()) === 'retained draft' &&
      !receipts.includes(data.operationId) &&
      (python
        ? answer.ok() && matches(body, data.operationId, 'interrupt')
        : answer.status() === 422 &&
          answer.headers()['x-rc-stub'] === 'true' &&
          body.code === 'NOT_IMPLEMENTED' &&
          body.phase === 'before_dispatch' &&
          (await stop.isVisible()) &&
          !(await button(page, '核对操作').count())),
    python
      ? '确认后只中断原轮次，回执与原编号匹配，停止入口撤下'
      : 'Rust H093 派发前拒绝，活动轮次仍在，无假成功或按编号重试',
  )
}
async function run(page, writes, activate) {
  const ctx = await open(page, activate)
  await deliver(ctx)
  await lost(ctx)
  await interrupt(ctx)
}
await pair(() => fixture(narrow, run, permit))
