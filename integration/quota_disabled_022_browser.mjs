// 022 A Chromium. Hold the second H064 while the previous value and its dialog are visible.
import { pathToFileURL } from 'node:url'

const workspace = (file) => import(pathToFileURL(process.cwd() + '/tests/workspace/' + file + '.mjs'))
const { withWorkspaceFixture } = await workspace('fixture')
const { loginWorkspace } = await workspace('login')
const codes = { 401: 'AUTH_REQUIRED', 409: 'STALE_SCOPE', 503: 'TARGET_READ_UNAVAILABLE' }

async function observe(ctx, row) {
  const { page, sessionRow } = ctx
  const limits = '**/targets/east/limits'
  const session = '**/auth/session'
  const east = page.getByRole('button', { name: /额度 75% · 60%/ })
  const west = page.getByRole('button', { name: /额度 30% · 60%/ })
  const dialog = page.getByRole('dialog', { name: '账户额度', exact: true })
  const old = dialog.getByText(/剩余 75%/)
  const login = page.getByRole('button', { name: '登录', exact: true })
  const gates = [Promise.withResolvers(), Promise.withResolvers()]
  const auth = Promise.withResolvers()
  const frame = () => page.evaluate(() => new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r))))
  const events = () => page.evaluate(() => window.expiredCount)
  const visible = async () => ({
    button: await east.isVisible(), dialog: await dialog.isVisible(), value: await old.isVisible(),
    login: await login.isVisible(), expired: await events(), checks: row.h027,
  })
  try {
    page.setDefaultTimeout(9000)
    row.browser = page.context().browser().version()
    page.on('pageerror', () => row.pageErrors++)
    await page.addInitScript(() => {
      window.expiredCount = 0
      window.addEventListener('codex-rc:auth-expired', () => window.expiredCount++)
    })
    row.stage = 'login'
    ctx.updateAttention(false, undefined, false)
    await loginWorkspace(ctx)
    row.stage = 'seed'
    const epoch = ctx.versions.east.epoch
    const start = Date.now()
    await page.clock.setFixedTime(new Date(start))
    const choose = (name) => sessionRow('项目 ' + name).locator('.thread-row').click()
    const [seed] = await Promise.all([page.waitForResponse(limits), choose('A')])
    row.seed = seed.status()
    await east.waitFor()
    await page.route(session, async (route) => {
      if (route.request().method() !== 'GET') row.unexpected++
      row.h027++
      await auth.promise
      await route.fulfill({ json: { authenticated: false } })
    })
    await page.route(limits, async (route) => {
      if (route.request().method() !== 'GET') row.unexpected++
      const index = row.h064++
      const status = index === 0 ? row.status : 401
      if (gates[index]) await gates[index].promise
      await route.fulfill({ status, json: { code: codes[status], detail: 'synthetic refusal' } })
    })
    for (const [index, status] of (row.status === 401 ? [401] : [row.status, 401]).entries()) {
      row.stage = 'switch'
      await choose('B')
      await west.waitFor()
      await page.clock.setFixedTime(new Date(start + 30000 * (index + 1)))
      await Promise.all([page.waitForRequest(limits), choose('A')])
      row.stage = 'pending'
      await east.click()
      await old.waitFor()
      row.held.push(await visible())
      row.stage = 'release'
      const answer = page.waitForResponse(limits)
      gates[index].resolve()
      row.responses.push((await answer).status())
      if (status !== 401) {
        row.stage = 'stale'
        await dialog.getByText('暂时无法更新，显示上次有效额度。', { exact: true }).waitFor()
        row.stale = await visible()
        await dialog.getByRole('button', { name: '关闭额度详情', exact: true }).click()
        await page.getByRole('button', { name: /额度 75% · 60% · 旧/ }).waitFor()
        continue
      }
      row.stage = 'verify'
      await dialog.waitFor({ state: 'hidden' })
      await frame()
      row.checking = await visible()
      // Repeat the notification, not the network request. Keep H027 gated until the app handles it.
      await page.evaluate(() => window.dispatchEvent(new Event('codex-rc:auth-expired')))
      await frame()
      row.duplicate = await visible()
      row.stage = 'signed-out'
      const identity = page.waitForResponse(session)
      auth.resolve()
      row.identity = (await identity).status()
      await login.waitFor()
      await page.getByLabel('用户名', { exact: true }).waitFor()
      row.final = await visible()
      row.loginPath = new URL(page.url()).pathname === '/login'
      row.sameEpoch = !!epoch && ctx.versions.east.epoch === epoch
      row.commands = ctx.commandWrites.length
      row.stage = 'complete'
    }
  } finally {
    for (const gate of gates) gate.resolve()
    auth.resolve()
  }
}

for (const status of [401, 409, 503]) {
  const row = { status, stage: 'setup', pageErrors: 0, unexpected: 0, h027: 0, h064: 0, responses: [], held: [] }
  try {
    await withWorkspaceFixture((ctx) => observe(ctx, row))
  } catch (error) {
    row.error = error.name
    process.exitCode = 1
  }
  console.log(JSON.stringify(row))
}
