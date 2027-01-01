// 022 A. Measure H064 abort and resubscription independently on the same page.
import { pathToFileURL } from 'node:url'
import { performance } from 'node:perf_hooks'

const workspace = (file) => import(pathToFileURL(process.cwd() + '/tests/workspace/' + file + '.mjs'))
const { withWorkspaceFixture } = await workspace('fixture')
const { loginWorkspace } = await workspace('login')
const row = { sockets: [], routes: [], stage: 'setup', pageErrors: 0 }
const start = performance.now()
const now = () => Math.round(performance.now() - start)
try {
  await withWorkspaceFixture(async (ctx) => {
    const { page, sessionRow, controls } = ctx
    row.browser = page.context().browser().version()
    page.setDefaultTimeout(9000)
    page.on('pageerror', () => row.pageErrors++)
    await page.addInitScript(() => {
      const original = window.fetch
      const events = window.fixtureQuotaEvents = []
      const stamp = () => Math.round(performance.now())
      window.fetch = function (path, options) {
        if (typeof path === 'string' && path.endsWith('/targets/east/limits')) {
          const event = { started: stamp(), get: options.method === 'GET' }
          events.push(event)
          options.signal.addEventListener('abort', () => { event.aborted = stamp() }, { once: true })
        }
        return original.apply(this, arguments)
      }
    })
    ctx.updateAttention(false, undefined, false)
    row.stage = 'login'
    await loginWorkspace(ctx)
    const first = controls.eventSocket
    const epoch = ctx.versions.east.epoch
    const path = '**/targets/east/limits'
    const held = Promise.withResolvers()
    await page.route(path, async (route) => {
      row.routes.push(now())
      if (row.routes.length === 1) await held.promise
      await route.fallback()
    })
    try {
      row.stage = 'first'
      await Promise.all([page.waitForRequest(path), sessionRow('项目 A').locator('.thread-row').click()])
      await controls.waitForLiveSelection('east', 'shared')
      const input = page.getByLabel('会话消息输入')
      await input.fill('独立草稿')
      controls.liveSelection = null
      row.stage = 'close'
      row.close = now()
      await first.close({ code: 1001 })
      row.stage = 'resume'
      await controls.waitForLiveSelection('east', 'shared')
      row.subscribed = now()
      row.replaced = controls.eventSocket !== first
      row.sameEpoch = !!epoch && controls.liveSelection.scope.epoch === epoch && ctx.versions.east.epoch === epoch
      row.stage = 'quota'
      await page.getByRole('button', { name: /额度 75% · 60%/ }).waitFor()
      held.resolve()
      row.events = await page.evaluate(() => window.fixtureQuotaEvents)
      row.draft = (await input.inputValue()) === '独立草稿'
      row.commands = ctx.commandWrites.length
      row.stage = 'complete'
    } finally {
      held.resolve()
    }
  }, {
    holdVersions() {
      row.sockets.push(now())
      return false
    },
  })
} finally {
  console.log(JSON.stringify(row))
}
