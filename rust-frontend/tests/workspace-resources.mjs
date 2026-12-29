// Inspect the requests of the real app against the dependency graph from
// the same build. Sizes use the budget's gzip/raw convention, not HTTP headers.
import assert from 'node:assert/strict'
import { existsSync, readFileSync, readdirSync, statSync } from 'node:fs'
import { loadGroups } from '../scripts/build-dependencies.mjs'
import { engine } from './fixture-browser.mjs'
import { withWorkspaceFixture } from './workspace/fixture.mjs'
import { loginWorkspace } from './workspace/login.mjs'

const mode = process.argv[2] ?? 'targets'
const labels = { targets: '连接管理', users: '用户管理', tutorial: '使用教程' }
assert.ok(Object.hasOwn(labels, mode) && process.argv.length <= 3, 'Expected targets, users or tutorial')
const graph = JSON.parse(readFileSync(new URL('../.vite/budget-graph.json', import.meta.url)))
const dist = new URL('../dist/', import.meta.url)
const sizes = new Map()
for (const name of readdirSync(new URL('assets/', dist))) {
  if (!/\.(js|css)$/.test(name)) continue
  const file = 'assets/' + name
  const gz = new URL(file + '.gz', dist)
  sizes.set(file, { wire: statSync(existsSync(gz) ? gz : new URL(file, dist)).size })
}
const { login, incremental, collect, measure } = loadGroups(graph, sizes)
const panelGroup = mode === 'tutorial' ? 'TutorialPanel' : 'ManagementPanel'
const expected = collect([panelGroup], true).difference(login.union(incremental))
assert.ok(expected.size && collect([panelGroup]).isSubsetOf(expected), 'Panel should be lazy')

await withWorkspaceFixture(async (ctx) => {
  const { page, origin, api, controls } = ctx
  ctx.updateAttention(false, undefined, false)
  const assets = []
  const pending = new Set()
  let shell
  let failed = 0
  let usersRead = 0
  page.on('request', (request) => {
    const url = new URL(request.url())
    if (url.origin !== origin) return
    if (url.pathname === api + '/auth/login' && request.method() === 'POST') shell ??= new Set(assets)
    if (url.pathname === api + '/admin/users' && request.method() === 'GET') usersRead++
    if (/\.(js|css)$/.test(url.pathname)) {
      assets.push(url.pathname.slice(1))
      pending.add(request)
    }
  })
  page.on('response', (response) => {
    if (pending.has(response.request()) && !response.ok() && response.status() !== 304) failed++
  })
  page.on('requestfinished', (request) => pending.delete(request))
  page.on('requestfailed', (request) => {
    if (pending.delete(request)) failed++
  })
  async function loaded() {
    const deadline = performance.now() + 5000
    do {
      const before = assets.length
      await page.waitForTimeout(100)
      if (before === assets.length && !pending.size) {
        assert.equal(failed, 0, 'Asset request failed')
        return new Set(assets)
      }
    } while (performance.now() < deadline)
    assert.fail('Asset requests did not settle')
  }
  const button = (name) => page.getByRole('button', { name, exact: true })
  const dialog = (name) => page.getByRole('dialog', { name, exact: true })
  async function otherAccount() {
    await page.getByRole('button', { name: /用户账户菜单$/ }).click()
    await page.getByRole('menuitem', { name: '退出登录', exact: true }).click()
    await page.getByRole('heading', { name: '登录工作台' }).waitFor()
    controls.secondAccount = true
    await page.getByLabel('用户名', { exact: true }).fill('fixture')
    await page.getByLabel('密码', { exact: true }).fill('synthetic-fixture')
    await button('登录').click()
    await page.getByText('暂无连接可用，请前往连接管理配置。', { exact: true }).waitFor()
    await button(labels.users).waitFor()
    assert.equal(await dialog(labels.targets).count(), 0)
    assert.equal(await dialog(labels.users).count(), 0)
  }
  await loginWorkspace(ctx)
  await button('固定侧栏').press('Enter')
  await page.locator('.workspace.rail-expanded').waitFor()
  await button(labels.targets).waitFor()
  const list = await loaded()
  assert.ok(shell)
  const initial = list.difference(shell)
  const extra = initial.difference(incremental)
  const workspace = {
    engine,
    version: page.context().browser().version(),
    mode,
    shell: shell.size,
    workspace: initial.size,
    workspaceBytes: measure(initial),
    extra: [...extra],
    extraBytes: measure(extra),
  }
  console.log(JSON.stringify(workspace))
  assert.deepEqual(shell, login)
  assert.deepEqual(initial, incremental)
  assert.ok(measure(initial) <= 200000)
  if (mode === 'users') {
    await otherAccount()
    assert.deepEqual(await loaded(), list)
  }
  assert.equal(usersRead, 0)
  const open = async (entry) => {
    const panel = dialog(labels[entry])
    await button(labels[entry]).click()
    if (entry === 'targets') await panel.locator('.environment-card').first().waitFor()
    if (entry === 'users') await panel.getByLabel('fixture 的权限', { exact: true }).waitFor()
    if (entry === 'tutorial') await panel.getByRole('heading', { name: /安装与启动 SSH/ }).waitFor()
    await panel.getByRole('button', { name: entry === 'tutorial' ? '关闭使用教程' : '关闭管理面板' }).click()
    await panel.waitFor({ state: 'detached' })
    return loaded()
  }
  const added = (await open(mode)).difference(list)
  assert.deepEqual(added, expected)
  const firstCount = assets.length
  await open(mode)
  assert.equal(assets.length, firstCount, 'Reopening must not request JS or CSS, even from the same URL')
  if (mode === 'targets') {
    await otherAccount()
    assert.equal(usersRead, 0)
    await open('users')
    assert.equal(assets.length, firstCount)
  }
  assert.equal(usersRead > 0, mode !== 'tutorial')
  console.log(
    JSON.stringify({
      engine,
      mode,
      firstOpen: added.size,
      firstBytes: measure(added),
      secondOpen: assets.length - firstCount,
      usersRead,
    }),
  )
})
