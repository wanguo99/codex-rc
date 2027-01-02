// Called only from fe13_order_seen.py on an isolated two-target Python fixture.
import assert from 'node:assert/strict'
import { resolve } from 'node:path'
import { createInterface } from 'node:readline'
import { pathToFileURL } from 'node:url'
const { engine, launchFixtureBrowser } = await import(
  pathToFileURL(resolve(process.argv[2], 'tests/fixture-browser.mjs'))
)
const input = createInterface({ input: process.stdin })
const lines = input[Symbol.asyncIterator]()
const message = async () => JSON.parse((await lines.next()).value)
const { origin, password, narrow, targets, thread } = await message()
assert.match(origin, /^https:\/\/127\.0\.0\.1:\d+$/)
const [alpha, beta] = targets
const order = origin + '/api/v2/session-order'
const endpoint = origin + '/api/v2/targets/' + alpha + '/preferences'
const browser = await launchFixtureBrowser()
const mutations = []
const failures = []
try {
  const page = await browser.newPage({
    ignoreHTTPSErrors: true,
    serviceWorkers: 'block',
    viewport: narrow ? { width: 390, height: 844 } : { width: 1360, height: 840 },
    hasTouch: narrow,
  })
  page.setDefaultTimeout(12000)
  const activate = (el) => (narrow ? el.tap() : el.click())
  const button = (name) => page.getByRole('button', { name, exact: true })
  const rows = page.locator('.thread-list .thread-row.row-reorderable')
  async function ranked(names, sort = 'manual') {
    await page.waitForFunction(
      ({ names, sort }) => {
        const items = [...document.querySelectorAll('.thread-list .row-reorderable .session-title-text')]
        return (
          document.querySelector('select[aria-label="会话排序"]')?.value === sort &&
          items.length === names.length &&
          items.every((el, i) => el.textContent.trim() === names[i])
        )
      },
      { names, sort },
    )
  }
  page.on('pageerror', (error) => failures.push(error.name))
  await page.route('**/*', (route) => {
    const req = route.request()
    const url = new URL(req.url())
    if (url.origin !== origin && url.protocol !== 'data:') {
      failures.push('external')
      return route.abort()
    }
    if (req.method() !== 'GET' && (url.pathname.startsWith('/api/v2/targets/') || url.href === order))
      mutations.push([req.method(), url.href])
    return route.continue()
  })
  await page.goto(origin)
  await page.getByLabel('用户名', { exact: true }).fill('fixture-one')
  await page.getByLabel('密码', { exact: true }).fill(password)
  await activate(button('登录'))
  await ranked(['alpha', 'beta'], 'recent')
  const [reply] = await Promise.all([page.waitForResponse(order), rows.first().press('ArrowDown')])
  assert.equal(reply.status(), 200)
  const saved = await reply.json()
  assert.deepEqual(
    saved.map((v) => [v.targetId, v.manualRanks]),
    [
      [beta, { [thread]: 0 }],
      [alpha, { [thread]: 1 }],
    ],
  )
  await ranked(['beta', 'alpha'])
  const unread = rows.nth(1).getByLabel('未读消息')
  const markers = page.getByLabel('未读消息')
  const step = async (name) => {
    console.log(JSON.stringify({ step: name }))
    return message()
  }
  await step('sort')
  await unread.waitFor()
  assert.equal(await markers.count(), 1)
  const [receipt, { revised }] = await Promise.all([
    page.waitForResponse(
      async (r) =>
        r.url() === endpoint && r.request().method() === 'GET' && r.ok() && (await r.json()).revision === 2,
    ),
    step('unread'),
  ])
  assert.deepEqual(await receipt.json(), revised)
  await ranked(['beta', 'alpha'])
  await unread.waitFor({ state: 'detached' })
  assert.equal(await markers.count(), 0)
  const { seen } = await step('legacy')
  await unread.waitFor()
  assert.equal(await markers.count(), 1)
  await activate(button('批量管理'))
  await page.getByLabel('选择会话 alpha', { exact: true }).check()
  await page.getByLabel('批量操作').selectOption('seen')
  const [marked] = await Promise.all([
    page.waitForResponse((r) => r.url() === endpoint && r.request().method() === 'PATCH'),
    activate(button('确认（1）')),
  ])
  assert.equal(marked.status(), 200)
  const data = { pins: [], manualOrder: [], seen: { [thread]: seen } }
  assert.deepEqual(marked.request().postDataJSON(), {
    connectionEpoch: revised.epoch,
    scope: revised.scope,
    revision: 2,
    data,
  })
  assert.deepEqual(await marked.json(), { ...revised, revision: 3, data })
  await button('确认（0）').waitFor()
  await activate(button('关闭批量管理'))
  await ranked(['beta', 'alpha'])
  assert.equal(await markers.count(), 0)
  await page.reload()
  await ranked(['beta', 'alpha'])
  assert.equal(await markers.count(), 0)
  assert.deepEqual(mutations, [
    ['PATCH', order],
    ['PATCH', endpoint],
  ])
  assert.deepEqual(failures, [])
  console.log(
    JSON.stringify({ step: 'mark', engine, version: browser.version(), orderWrites: 1, seenWrites: 1 }),
  )
} finally {
  input.close()
  await browser.close()
}
