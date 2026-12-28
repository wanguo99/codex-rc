import assert from 'node:assert/strict'
import { test } from 'node:test'
import { panel } from './panel.mjs'

const button = (page, name) => page.getByRole('button', { name, exact: true })
const agents = [
  { id: 'one', title: '甲代理', status: 'active' },
  { id: 'two', title: '乙代理', status: 'notLoaded' },
]
async function children(t, options = {}) {
  const page = await panel(t, { section: 'children', ...options })
  await page.evaluate(async (children) => {
    task.reply = (index, text, nextCursor = null) =>
      task.resolve(index, {
        nextCursor,
        turns: [{ id: text, items: [{ id: text, type: 'agentMessage', text }] }],
      })
    await task.resolve(0, { hasChildren: true, children })
  }, agents)
  await page.getByText('甲代理', { exact: true }).waitFor()
  return page
}

test('W19-095/099/102 cyclic page cursors clear both agent history and the cached group', async (t) => {
  const page = await children(t)
  await page.getByText('甲代理', { exact: true }).click()
  await page.evaluate(() => task.reply(1, '末轮', 'a'))
  const earlier = button(page, '加载更早消息')
  await earlier.click()
  await page.evaluate(() => task.reply(2, '上轮', 'b'))
  assert.deepEqual(await page.locator('.task-text').allTextContents(), ['上轮', '末轮'])
  await earlier.click()
  await page.evaluate(() => task.reply(3, '循环页', 'a'))
  assert.equal(await earlier.count(), 0)
  assert.equal(await page.locator('.task-text').count(), 0)
  assert.match(await page.getByRole('alert').innerText(), /历史分页未推进/)
  await button(page, '返回子智能体').click()
  assert.equal(await page.getByText('甲代理', { exact: true }).count(), 0)
  assert.deepEqual(
    await page.evaluate(() =>
      task.reads.map(({ section, child, cursor }) => [section, child ?? null, cursor ?? null]),
    ),
    [
      ['children', null, null],
      ['transcript', 'one', null],
      ['transcript', 'one', 'a'],
      ['transcript', 'one', 'b'],
      ['children', null, null],
    ],
  )
  assert.deepEqual(await page.evaluate(() => task.writes), [])
})

test('W19-099/100/101 a busy retry keeps the same child and cursor, denial drops all old content', async (t) => {
  const page = await children(t)
  await page.getByText('甲代理', { exact: true }).click()
  await page.evaluate(() => task.reply(1, '已有一轮', 'before'))
  const earlier = button(page, '加载更早消息')
  await earlier.click()
  await page.evaluate(async () => {
    const { ApiError } = await import('/src/adapters/http/client.ts')
    task.reads[2].reject(new ApiError('暂时繁忙', 429))
  })
  await page.getByRole('alert').waitFor()
  assert.equal(await page.locator('.task-text').innerText(), '已有一轮')
  await earlier.click()
  await page.evaluate(() => task.reject(3, '无权读取'))
  assert.deepEqual(
    await page.evaluate(() => task.reads.slice(2).map(({ child, cursor }) => [child, cursor])),
    [
      ['one', 'before'],
      ['one', 'before'],
    ],
  )
  assert.equal(await page.locator('.task-text').count(), 0)
  assert.equal(await earlier.count(), 0)
  await button(page, '返回子智能体').click()
  assert.deepEqual(await page.evaluate(() => [task.reads.at(-1).section, task.writes]), ['children', []])
})

test('W19-080/082/089/094/103/104 late content cannot replace the next child on a narrow screen', async (t) => {
  const page = await children(t, { viewport: { width: 375, height: 570 } })
  await page.getByText('甲代理', { exact: true }).click()
  await button(page, '返回子智能体').click()
  await page.getByText('历史记录 · 1').click()
  await page.getByText('乙代理', { exact: true }).click()
  await page.evaluate(async () => {
    await task.reply(2, '仅属于乙')
    await task.reply(1, '不再属于当前对话')
  })
  assert.deepEqual(await page.locator('.task-text').allTextContents(), ['仅属于乙'])
  assert.deepEqual(await page.evaluate(() => task.reads.slice(1).map((r) => [r.child, r.signal.aborted])), [
    ['one', true],
    ['two', false],
  ])
  await button(page, '返回子智能体').click()
  assert.ok(await page.getByText('乙代理', { exact: true }).isVisible())
  assert.deepEqual(await page.evaluate(() => [task.reads.length, task.writes]), [3, []])
})

test('W19-045/048/058 agent reads stop immediately on detach and after unmount', async (t) => {
  const page = await children(t)
  await page.getByText('甲代理', { exact: true }).click()
  await page.evaluate(async () => {
    await task.update({ attached: false })
    await task.reply(1, '过期正文')
    await task.update({ attached: true })
  })
  assert.equal(await page.getByText('过期正文').count(), 0)
  assert.equal(await page.getByText('甲代理', { exact: true }).count(), 0)
  assert.deepEqual(
    await page.evaluate(() => {
      task.app.unmount()
      return [task.reads.slice(1).map((r) => [r.section, r.signal.aborted]), task.writes]
    }),
    [
      [
        ['transcript', true],
        ['children', true],
      ],
      [],
    ],
  )
})
