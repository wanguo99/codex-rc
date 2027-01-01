// Two independent devices for one synthetic account. The native fixture accepts
// one text call with an inconclusive result. Only one explicit review may pass.
import assert from 'node:assert/strict'
import { api, narrow, button, fixture, pair, check } from './registry_fixture.mjs'
import {
  base,
  selected,
  epoch,
  firstText,
  permit,
  open,
  message,
  matches,
  journal,
} from './delivery_fixture.mjs'

let operation,
  path,
  review,
  sent = false,
  reviewed = false
const same = (row, done = false) => matches(row, operation, 'message', 'unknown') && row.reviewed === done
function protect(owner, req) {
  if (req.method() !== 'POST') return permit(req)
  if (!owner) return false
  if (!sent && permit(req) && req.url() === selected + '/messages' && req.postDataJSON().text === firstText) {
    sent = true
    return true
  }
  if (!reviewed && req.url() === review && JSON.stringify(req.postDataJSON()) === '{}') {
    reviewed = true
    return true
  }
  return false
}
const device = (owner, fn) =>
  fixture(
    narrow,
    async (page, writes, activate) => fn(await open(page, activate)),
    (req) => protect(owner, req),
  )

async function submit(ctx) {
  const { input, send, activate, page, writes } = ctx
  await input.fill(firstText)
  const pending = page.waitForResponse(selected + '/messages')
  await activate(send)
  const response = await pending
  operation = writes[0].operationId
  path = base + '/operations/' + operation
  review = path + '/review'
  assert.ok(
    response.ok() &&
      same(await response.json()) &&
      message(writes[0], firstText, null) &&
      writes.length === 1,
  )
  await button(page, '核对上次操作').waitFor()
  await input.fill('new unsent')
}

const marker = (page, done = false) => button(page, done ? '已核对，发送结果仍未知' : '发送结果待核对')
async function readBack(ctx, kind) {
  const { page, writes, control, activate } = ctx
  const force = kind === 'all'
  const done = kind === 'reviewed'
  const current = force ? button(page, '核对操作') : marker(page, done)
  await current.waitFor()
  await page
    .locator('.composer button:enabled')
    .filter({ hasText: '核对操作' })
    .waitFor({ state: done ? 'hidden' : 'visible' })
  const urls = [
    selected + '/control',
    base + '/operations?' + new URLSearchParams({ threadId: control.thread.id }),
    api + 'targets',
  ]
  const order = []
  // Background device reads may start before activation. For a message badge
  // count only reads which begin after its exact receipt has arrived.
  let exactArrived = false
  const accepted = (response) => {
    if (response.ok() && response.url() === path && order.includes(response.request())) exactArrived = true
  }
  const record = (req) => {
    if (req.url() === path || ((force || exactArrived) && urls.includes(req.url()))) order.push(req)
  }
  page.on('response', accepted)
  page.on('request', record)
  const reads = Promise.all(
    [...urls, path].map((url) =>
      page.waitForResponse((r) => r.url() === url && order.includes(r.request()) && r.ok()),
    ),
  )
  if (kind === 'keyboard') await current.press('Enter')
  else await activate(current)
  const replies = await reads
  page.off('request', record)
  page.off('response', accepted)
  const [fresh, recent, environments, exact] = await Promise.all(replies.map((r) => r.json()))
  const index = order.indexOf(replies[3].request())
  const aligned =
    order.every((r) => r.method() === 'GET') &&
    replies
      .slice(0, 3)
      .every((r) => (force ? order.indexOf(r.request()) < index : order.indexOf(r.request()) > index)) &&
    fresh.epoch === epoch &&
    fresh.thread.id === control.thread.id &&
    fresh.targetId === control.targetId &&
    environments.items.some(
      (t) => t.id === fresh.targetId && t.manageable && t.connectionState === 'online',
    ) &&
    recent.items.length === 1 &&
    same(recent.items[0], done) &&
    same(exact, done)
  const mark = marker(page, done)
  const retained =
    (await mark.isVisible()) &&
    (await mark.textContent().then((s) => s.trim() === '?')) &&
    writes.length === 1 &&
    (await ctx.input.inputValue()) === 'new unsent' &&
    !(await button(page, '发送失败').count()) &&
    !(await button(page, '重新发送').count())
  if (force) {
    check(
      'W21-005',
      aligned && retained && (await journal(page, operation)) && !(await ctx.send.count()),
      '点击核对操作，先读控制、近期记录与连接，再按本页待核对编号单读，结果仍未知，发送保持禁用',
    )
  } else if (!done) {
    check(
      kind === 'keyboard' ? 'W17-139' : 'W17-138',
      aligned && retained && (await journal(page, operation)) && !(await ctx.send.count()),
      (kind === 'keyboard' ? '问号按 Enter' : '激活问号') +
        ' 按原编号读取同一设备会话的未核对消息，再刷新控制、记录和权限，保留问号且无重发',
    )
  } else {
    check(
      'W17-140',
      aligned && retained && !(await journal(page, operation)),
      '再次激活已人工核对的问号，复读原编号及已核对状态，三项控制重读未改变原生结果或追加消息',
    )
    await ctx.send.waitFor()
    check(
      'W17-144',
      same(exact, true) &&
        same(recent.items[0], true) &&
        (await mark.isEnabled()) &&
        retained &&
        !(await button(page, '核对上次操作').count()) &&
        writes.length === 1,
      '已核对仍未知可再次复查，恢复后续手工输入，原消息不提供自动重发',
    )
  }
}

async function history(ctx) {
  const { page, activate, control } = ctx
  const url = base + '/operation-history?' + new URLSearchParams({ threadId: control.thread.id })
  const pending = page.waitForResponse(url)
  await activate(button(page, '核对上次操作'))
  const dialog = page.getByRole('dialog', { name: '会话操作记录', exact: true })
  const row = dialog.locator('.operation-history-item')
  const mark = button(dialog, '已在原终端核对')
  await mark.waitFor()
  const response = await pending
  const data = await response.json()
  assert.ok(
    response.ok() &&
      data.items.length === 1 &&
      same(data.items[0]) &&
      (await row.getByText(operation, { exact: true }).isVisible()),
  )
  const submit = async () => {
    page.once('dialog', async (dialog) => {
      if (
        dialog.type() === 'confirm' &&
        dialog.message().includes('原终端') &&
        dialog.message().includes('不会再次提交')
      )
        await dialog.accept()
      else await dialog.dismiss()
    })
    await activate(mark)
  }
  const updated = row.getByText('结果未知 · 已人工核对', { exact: true })
  return {
    submit,
    updated,
    mark,
    close: async () => {
      await activate(button(dialog, '关闭操作记录'))
      await dialog.waitFor({ state: 'detached' })
    },
  }
}

async function compete(owner, session) {
  await device(false, async (peer) => {
    const second = await history(peer)
    const unblock = Promise.withResolvers()
    const gate = Promise.withResolvers()
    let held = false
    const count = []
    peer.page.on('request', (req) => {
      if (req.url() === review) count.push(req)
    })
    await peer.page.route(
      path,
      async (route) => {
        assert.equal(route.request().method(), 'GET')
        gate.resolve(route.request())
        await unblock.promise
        await route.continue()
      },
      { times: 1 },
    )
    const reread = peer.page.waitForResponse(path)
    try {
      await second.submit()
      const req = await gate.promise
      held = req.url() === path && (await second.mark.isDisabled())
      const first = owner.page.waitForResponse(review)
      await session.submit()
      const response = await first
      assert.ok(response.ok() && same(await response.json(), true))
      await session.updated.waitFor()
    } finally {
      unblock.resolve()
    }
    const current = await reread
    await second.updated.waitFor()
    check(
      'W21-065',
      held &&
        reviewed &&
        current.ok() &&
        current.request() === (await gate.promise) &&
        same(await current.json(), true) &&
        count.length === 0 &&
        peer.writes.length === 0 &&
        owner.writes.length === 1 &&
        !(await second.mark.count()),
      '第二台设备确认后暂缓按号复读，首台在此期间已核对。同号实读返回已核对，第二台更新本行，零核对写入、零消息写入',
    )
    await second.close()
  })
}
await pair(() =>
  device(true, async (owner) => {
    await submit(owner)
    await readBack(owner, 'all')
    await readBack(owner, 'pointer')
    await readBack(owner, 'keyboard')
    const session = await history(owner)
    await compete(owner, session)
    await session.close()
    await readBack(owner, 'reviewed')
  }),
)
