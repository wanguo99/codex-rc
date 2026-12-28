import assert from 'node:assert/strict'
import {
  api,
  mode,
  narrow,
  password,
  origin,
  button,
  login,
  fixture,
  pair,
  check,
} from './registry_fixture.mjs'
import { readerAccess } from './reader_fixture.mjs'

const { select, permit } = readerAccess({ search: true })
async function run(page, writes, activate) {
  const first = page.waitForResponse(api + 'targets')
  await page.goto(origin)
  const { deviceId } = await login(page, 'admin', password, activate)
  const target = (await (await first).json()).items[0]
  const row = page.locator('.thread-entry').filter({ has: page.getByText('alpha current', { exact: true }) })
  const url =
    select(api + 'targets/' + encodeURIComponent(target.id), await row.getAttribute('data-thread-id')) +
    '/history-search'
  await activate(row)
  await page.locator('.transcript').getByText('alpha paired message', { exact: true }).waitFor()
  await activate(button(page, '当前会话更多操作'))
  const actions = page.getByRole('region', { name: '全部操作', exact: true })
  await actions.locator('button.menu-action').first().waitFor()
  const expand = button(actions, '展开全部操作')
  if (await expand.isVisible()) await activate(expand)
  await activate(button(actions, '查找消息'))
  await page.getByLabel('查找已加载消息', { exact: true }).fill('paired')
  await activate(button(page, '搜索更早历史'))
  const dialog = page.getByRole('dialog', { name: '搜索会话历史' })
  const input = dialog.getByLabel('历史搜索词')
  await input.fill('paired')
  const replies = []
  page.on('response', (r) => {
    if (r.url() === url) replies.push(r)
  })
  await page.evaluate((url) => {
    const native = window.fetch
    let first = true
    window.fetch = async (input, init) => {
      const reply = await native(input, init)
      if (first && reply.url === url && reply.ok) {
        first = false
        await reply.text()
        throw new TypeError('Synthetic lost read')
      }
      return reply
    }
  }, url)
  await activate(button(dialog, '开始搜索'))
  const cards = dialog.locator('.history-search-results article')
  const rust = mode === 'rust'
  await (rust ? dialog.getByText('当前服务暂不支持此操作。', { exact: true }) : cards.first()).waitFor()
  assert.equal(writes.filter((p) => p === url).length, 2)
  assert.equal(replies.length, 2)
  const initial = replies[0].request().postDataJSON()
  assert.ok(initial.query === 'paired' && initial.archived === false && initial.cursor === null)
  for (const reply of replies) {
    const req = reply.request()
    assert.equal(req.method(), 'POST')
    assert.equal(await req.headerValue('x-rc-device'), deviceId)
    assert.deepEqual(req.postDataJSON(), initial)
    assert.ok(reply.ok() && (reply.headers()['x-rc-stub'] === 'true') === rust)
    if (!rust) {
      const data = await reply.json()
      assert.ok(
        data.matches.length === 1 &&
          data.matches[0].itemId === 'answer' &&
          data.matches[0].turnId === 'synthetic-turn',
      )
    }
  }
  check(
    rust ? 'W22-144.blocked' : 'W22-144',
    (await input.inputValue()) === 'paired' &&
      (await cards.count()) === (rust ? 0 : 1) &&
      (await button(dialog, '开始搜索').isEnabled()),
    rust
      ? '真实 H090 在首份交付中断后只按同设备同参数重试一次，返回占位。保留查询词，无命中或原文读取'
      : '一次明确搜索，丢弃首个实际查询答复后按同设备同参数自动重试一次，两次真实 H090 命中同一条，仅显示一次。没有写入会话或读取原文',
  )
}
await pair(() => fixture(narrow, run, permit))
