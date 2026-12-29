import assert from 'node:assert/strict'
import test from 'node:test'
import { withWorkspaceFixture } from '../workspace/fixture.mjs'
import { loginWorkspace } from '../workspace/login.mjs'

function control(phase) {
  const original = window.fetch
  let release
  const gate = new Promise((resolve) => (release = resolve))
  const startup = (window.startup = {
    release,
    active: {},
    index: {},
    history: [],
    shown: [],
    details: [],
    resolution: phase,
  })
  window.fetch = async function (input, init) {
    const endpoint = new URL(input, location.href).pathname.match(
      /^\/api\/v2\/targets\/(east|west)\/(active-threads|pending|threads|threads\/shared\/interactions)$/,
    )
    const result = await Reflect.apply(original, this, arguments)
    if (!endpoint || init?.method !== 'GET' || !result.ok) return result
    const [, target, kind] = endpoint
    if (kind === 'threads') {
      startup.history.push(target)
      await gate
      startup.shown.push(target)
      return result
    }
    const body = await result.clone().json()
    if (kind === 'active-threads') {
      const attempts = (startup.active[target] = (startup.active[target] ?? 0) + 1)
      if (attempts === 1 && (phase !== 'control' || target === 'east'))
        return Response.json({ ...body, loadedIds: [], threads: [] })
      return Response.json({
        ...body,
        threads: body.threads.map((t) =>
          t.id !== 'shared'
            ? t
            : {
                ...t,
                attached: true,
                needsAttention: true,
                pendingCount: 1,
                pendingKeys: ['same-request'],
                pendingUncertain: false,
                blockingAttention: true,
              },
        ),
      })
    }
    if (kind === 'pending') {
      startup.index[target] = (startup.index[target] ?? 0) + 1
      if (startup.resolution === 'empty') return Response.json({ ...body, items: [] })
      if (startup.resolution === 'partial')
        return Response.json({
          ...body,
          complete: false,
          items: body.items.map((t) => ({ ...t, attached: false })),
        })
    } else startup.details.push(target)
    return result
  }
}
const request = {
  key: 'same-request',
  title: '待确认',
  method: 'item/commandExecution/requestApproval',
  options: ['accept', 'decline'],
  reason: '合成场景',
  command: 'echo fixture',
  cwd: '/fixture/example',
  contextIncomplete: false,
  submitted: false,
}
for (const phase of ['ready', 'partial', 'empty', 'control']) {
  test('W08-010 W18-793 early empty active projection · ' + phase, (t) =>
    withWorkspaceFixture(async (ctx) => {
      const { page, versions, publish, sessionRow, controls } = ctx
      page.setDefaultTimeout(9500)
      controls.windowFixtures = { east: [request], west: [request] }
      await page.addInitScript(control, phase)
      const login = loginWorkspace(ctx).catch((e) => e)
      const labels = ['项目 A', '项目 B']
      const badges = async () =>
        Promise.all(labels.map((x) => sessionRow(x).locator('.red-dot.big').isVisible()))
      let observation
      try {
        await page.waitForFunction(() => new Set(window.startup?.history).size === 2)
        if (phase === 'empty' || phase === 'partial') {
          await page.evaluate(() => {
            window.startup.resolution = 'ready'
          })
          versions.east.revision++
          versions.west.revision++
          publish()
          await page.waitForFunction(() => ['east', 'west'].every((t) => window.startup.index[t] >= 2))
        }
        const visible = await page
          .waitForFunction(
            () => document.querySelectorAll('.thread-entry .red-dot.big').length === 2,
            undefined,
            { timeout: 2400 },
          )
          .then(
            () => true,
            (e) => {
              if (e.name !== 'TimeoutError') throw e
              return false
            },
          )
        observation = {
          phase,
          visible,
          badges: await badges(),
          rows: await page.locator('.thread-entry').count(),
          ...(await page.evaluate(() => {
            const { release, ...rest } = window.startup
            return rest
          })),
        }
        t.diagnostic(JSON.stringify(observation))
      } finally {
        await page.evaluate(() => window.startup?.release())
      }
      const error = await login
      if (error) throw error
      await page.waitForFunction(() => new Set(window.startup.shown).size === 2)
      assert.deepEqual(await badges(), [true, true])
      assert.deepEqual(ctx.windowWrites, [])
      assert.equal(
        ctx.reads.some((path) => path.includes('/transcript')),
        false,
      )
      for (const title of labels) assert.equal(await sessionRow(title).count(), 1)
      assert.deepEqual(observation.shown, [])
      assert.deepEqual(
        observation.badges,
        [true, true],
        'Both authorized live rows must be published independently of the withheld history response',
      )
      assert.deepEqual(observation.active, { east: 2, west: phase === 'control' ? 1 : 2 })
    }),
  )
}
