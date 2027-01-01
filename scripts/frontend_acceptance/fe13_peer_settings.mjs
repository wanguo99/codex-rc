// Called only by the private loopback Python test. Never log credentials or response bodies.
import assert from 'node:assert/strict'
import { createInterface } from 'node:readline'
import { resolve } from 'node:path'
import { pathToFileURL } from 'node:url'

const { engine, launchFixtureBrowser } = await import(
  pathToFileURL(resolve(process.argv[2], 'tests/fixture-browser.mjs'))
)
const input = createInterface({ input: process.stdin })
const lines = input[Symbol.asyncIterator]()
async function message(stage) {
  const item = JSON.parse((await lines.next()).value)
  assert.equal(item.stage, stage)
  return item
}
const { origin, password, narrow, paths } = await message('ready')
assert.match(origin, /^https:\/\/127\.0\.0\.1:\d+$/)
const browser = await launchFixtureBrowser()
const mutations = []
const errors = []
const strip = '.session-status-bar'
const model = '模型与权限：'
const effort = '推理强度：'
const permission = '权限 '
const labels = (page) =>
  page
    .locator(strip + ' .model-control, ' + strip + ' .permission-control')
    .evaluateAll((buttons) => buttons.map((b) => b.getAttribute('aria-label')))

// Observe the status while waiting as well as at each checkpoint. The two
// targets have the same raw thread ID and different authenticated scopes.
async function watchScope(page, other) {
  return page.evaluateHandle(
    ({ strip, other }) => {
      const view = { crossed: false }
      const observer = new MutationObserver(() => {
        for (const button of document.querySelectorAll(strip + ' button')) {
          const label = button.getAttribute('aria-label') ?? ''
          if (
            label.includes('fixture-wrong') ||
            (other && /fixture-(safe|updated)|推理强度：(medium|high)/.test(label))
          )
            view.crossed = true
        }
      })
      observer.observe(document.body, { subtree: true, childList: true, attributeFilter: ['aria-label'] })
      return view
    },
    { strip, other },
  )
}

async function openTarget(index, mobile) {
  const page = await browser.newPage({
    ignoreHTTPSErrors: true,
    serviceWorkers: 'block',
    viewport: mobile ? { width: 390, height: 844 } : { width: 1360, height: 840 },
    hasTouch: mobile,
  })
  page.setDefaultTimeout(16000)
  const title = index ? 'beta' : 'alpha'
  let controls = 0
  page.on('pageerror', () => errors.push(title))
  page.on('request', (r) => {
    const path = new URL(r.url()).pathname
    if (r.method() === 'GET' && path === paths[index] + '/control') controls++
    if (r.method() !== 'GET' && path.includes('/threads/')) mutations.push(r.method())
  })
  await page.route('**/*', (route) => {
    const url = new URL(route.request().url())
    return url.origin === origin || url.protocol === 'data:' ? route.continue() : route.abort()
  })
  await page.goto(origin)
  await page.getByLabel('用户名', { exact: true }).fill('fixture-one')
  await page.getByLabel('密码', { exact: true }).fill(password)
  const activate = (el) => (mobile ? el.tap() : el.click())
  await activate(page.getByRole('button', { name: '登录', exact: true }))
  const row = page
    .locator('.thread-entry')
    .filter({ has: page.getByText(title, { exact: true }) })
    .first()
  const loaded = page.waitForResponse(origin + paths[index] + '/control')
  await activate(row)
  assert.equal((await loaded).status(), 200)
  await page.getByRole('heading', { name: title, exact: true }).waitFor()
  await page
    .locator(strip)
    .getByRole('button', { name: model + 'fixture', exact: true })
    .waitFor({ state: 'attached' })
  await page.locator('.attach-button:enabled').waitFor()
  const draft = 'draft ' + title
  await page.getByLabel('会话消息输入').fill(draft)
  return { page, draft, controls: () => controls, title, scope: await watchScope(page, index === 1) }
}
try {
  const [a, b] = await Promise.all([openTarget(0, narrow), openTarget(1, !narrow)])
  const other = await labels(b.page)
  assert.ok(other.includes(model + 'fixture'))
  for (const page of [a.page, b.page]) assert.ok((await labels(page)).includes(effort + '默认'))
  let last = a.controls()
  const counts = []
  console.log(JSON.stringify({ stage: 'ready', engine, version: browser.version() }))
  for (const stage of ['model', 'profile', 'native', 'partial']) {
    const expected = await message(stage)
    const names = [model + expected.model, effort + expected.reasoningEffort]
    if (expected.permissionProfile) names.push(permission + expected.permissionProfile + '，选择权限模式')
    await a.page.waitForFunction(
      ({ strip, names }) => {
        const items = Array.from(document.querySelectorAll(strip + ' button'), (el) =>
          el.getAttribute('aria-label'),
        )
        return names.every((name) => items.includes(name))
      },
      { strip, names },
    )
    const current = await labels(a.page)
    assert.ok(names.every((name) => current.includes(name)))
    assert.deepEqual(await labels(b.page), other)
    for (const { page, draft, title, scope } of [a, b]) {
      assert.equal(await scope.evaluate((view) => view.crossed), false)
      assert.ok(await page.getByRole('heading', { name: title, exact: true }).isVisible())
      assert.equal(await page.getByLabel('会话消息输入').inputValue(), draft)
    }
    assert.ok(a.controls() > last)
    counts.push(a.controls() - last)
    last = a.controls()
    assert.deepEqual(mutations, [])
    assert.deepEqual(errors, [])
    console.log(JSON.stringify({ stage, controls: counts }))
  }
} finally {
  input.close()
  await browser.close()
}
