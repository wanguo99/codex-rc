// The temporary server owns the credentials. Only pass back counts, device modes and test stages.
import assert from 'node:assert/strict'
import { resolve } from 'node:path'
import { pathToFileURL } from 'node:url'

const { engine, launchFixtureBrowser } = await import(
  pathToFileURL(resolve(process.argv[2], 'tests/fixture-browser.mjs'))
)
let input = ''
for await (const part of process.stdin) input += part
const { origin, password, target, old, second, hidden, term, connectionEpoch, scope, revision } =
  JSON.parse(input)
assert.match(origin, /^https:\/\/127\.0\.0\.1:\d+$/)
const browser = await launchFixtureBrowser()
const endpoint = origin + '/api/v2/session-order'
const sort = (page) => page.getByLabel('会话排序', { exact: true })
const titles = (page) => page.locator('.thread-list .thread-entry .session-title-text')
const rows = (page, count) =>
  page.waitForFunction(
    (n) => document.querySelectorAll('.thread-list .thread-entry .session-title-text').length === n,
    count,
  )
let writes = 0
let errors = 0
let stage = 'login'

async function login(mobile) {
  const context = await browser.newContext({
    ignoreHTTPSErrors: true,
    serviceWorkers: 'block',
    ...(mobile && { viewport: { width: 390, height: 844 }, hasTouch: true }),
  })
  const page = await context.newPage()
  page.setDefaultTimeout(12000)
  await page.route('**/*', (route) => {
    const url = new URL(route.request().url())
    return url.origin === origin || url.protocol === 'data:' ? route.continue() : route.abort()
  })
  page.on('pageerror', () => errors++)
  page.on('request', (r) => {
    if (r.url() === endpoint) writes++
  })
  await page.goto(origin)
  await page.getByLabel('用户名', { exact: true }).fill('fixture-one')
  await page.getByLabel('密码', { exact: true }).fill(password)
  await page.getByRole('button', { name: '登录' }).click()
  await rows(page, 4)
  assert.equal(await sort(page).inputValue(), 'recent')
  return page
}

try {
  const pages = await Promise.all([login(false), login(true)])
  const [desktop, mobile] = pages
  const modes = () => Promise.all(pages.map((page) => sort(page).inputValue()))
  const reload = async () => {
    await Promise.all(
      pages.map(async (page) => {
        await page.reload()
        await rows(page, 4)
      }),
    )
    assert.deepEqual(await modes(), ['manual', 'recent'])
  }
  stage = 'modes'
  await sort(desktop).selectOption('manual')
  assert.deepEqual(await modes(), ['manual', 'recent'])
  await reload()
  assert.equal(writes, 0)

  stage = 'filter'
  await desktop.getByRole('button', { name: '搜索会话', exact: true }).click()
  const search = desktop.getByRole('textbox', { name: '搜索会话' })
  await search.fill(term)
  await search.press('Enter')
  await rows(desktop, 2)
  const firstName = term + 'first'
  const nextName = term + 'second'
  assert.deepEqual(await titles(desktop).allTextContents(), [firstName, nextName])

  stage = 'move'
  const [response] = await Promise.all([
    desktop.waitForResponse(endpoint),
    desktop.locator('.thread-list .thread-row.row-reorderable').nth(1).press('ArrowUp'),
  ])
  assert.equal(response.status(), 200)
  assert.equal(response.request().method(), 'PATCH')
  assert.deepEqual(response.request().postDataJSON(), {
    pinned: false,
    targets: [{ targetId: target, connectionEpoch, scope, revision, positions: { [second]: 0, [old]: 1 } }],
  })
  stage = 'receipt'
  const saved = await response.json()
  assert.equal(saved.length, 1)
  assert.equal(saved[0].targetId, target)
  assert.deepEqual(saved[0].manualRanks, { [second]: 0, [old]: 1 })
  assert.deepEqual(saved[0].data.manualOrder, [second, hidden, old])
  assert.equal(saved[0].revision, revision + 1)
  assert.equal(await sort(mobile).inputValue(), 'recent')
  assert.deepEqual(await titles(desktop).allTextContents(), [nextName, firstName])

  stage = 'restore'
  await reload()
  const names = await titles(desktop).allTextContents()
  assert.deepEqual([...names].sort(), ['beta', nextName, firstName, 'third'].sort())
  assert.ok(names.indexOf(nextName) < names.indexOf(firstName))
  assert.equal(writes, 1)
  assert.equal(errors, 0)
  console.log(
    JSON.stringify({ stage: 'done', engine, version: browser.version(), writes, modes: await modes() }),
  )
} catch {
  console.log(JSON.stringify({ stage }))
  process.exitCode = 1
} finally {
  await browser.close()
}
