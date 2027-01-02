// 022 A. Keep the original two-target user flow, distinguish a cancelled GET from an unbroken retry.
import { pathToFileURL } from 'node:url'
import { performance } from 'node:perf_hooks'

const workspace = (file) => import(pathToFileURL(process.cwd() + '/tests/workspace/' + file + '.mjs'))
const { withWorkspaceFixture } = await workspace('fixture')
const { loginWorkspace } = await workspace('login')
const row = { requests: [], failed: [], pageErrors: 0, stage: 'setup' }
const start = performance.now()
const now = () => Math.round(performance.now() - start)
try {
  await withWorkspaceFixture(async (ctx) => {
    const { page, sessionRow, controls, commandWrites } = ctx
    page.setDefaultTimeout(9000)
    row.browser = page.context().browser().version()
    page.on('pageerror', () => row.pageErrors++)
    ctx.updateAttention(false, undefined, false)
    row.stage = 'login'
    await loginWorkspace(ctx)
    const initial = controls.eventSocket
    const epoch = ctx.versions.east.epoch
    const path = '**/targets/east/limits'
    const held = Promise.withResolvers()
    const requests = []
    page.on('requestfailed', (request) => {
      const index = requests.indexOf(request)
      if (index !== -1) row.failed.push([index, now()])
    })
    await page.route(path, async (route) => {
      requests.push(route.request())
      row.requests.push([now(), route.request().method() === 'GET', controls.eventSocket !== initial])
      if (requests.length === 1) await held.promise
      await route.fallback()
    })
    try {
      row.stage = 'first'
      await Promise.all([page.waitForRequest(path), sessionRow('项目 A').locator('.thread-row').click()])
      const input = page.getByLabel('会话消息输入')
      await input.fill('独立草稿')
      row.stage = 'close'
      const resumed = page.waitForResponse((r) =>
        r.url().endsWith('/targets/east/limits') && r.request() !== requests[0])
      row.close = now()
      await initial.close({ code: 1001 })
      row.stage = 'reconnect'
      const response = await resumed
      row.status = response.status()
      row.responseIndex = requests.indexOf(response.request())
      row.received = now()
      row.stage = 'east'
      const quota = page.getByRole('button', { name: /额度 75% · 60%/ })
      await quota.waitFor()
      held.resolve()
      row.stage = 'west'
      await sessionRow('项目 B').locator('.thread-row').click()
      await page.getByRole('button', { name: /额度 30% · 60%/ }).waitFor()
      row.stage = 'return'
      await sessionRow('项目 A').locator('.thread-row').click()
      await quota.waitFor()
      row.sameEpoch = !!epoch && ctx.versions.east.epoch === epoch
      row.draft = (await input.inputValue()) === '独立草稿'
      row.commands = commandWrites.length
      row.stage = 'complete'
    } finally {
      held.resolve()
    }
  })
} finally {
  console.log(JSON.stringify(row))
}
