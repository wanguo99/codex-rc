import { check } from './check.mjs'

const routed = (p, name) => p.locator('.session-status-bar').getByRole('button', { name })
const count = (p) => p.locator('.session-status-bar .quota-control').count()
const trace = (events) => events.filter(([, route]) => route === 'limits' || route === 'account')
const updated = (p, target) => p.waitForRequest('**/targets/' + target + '/limits', { timeout: 13000 })
const east = ['east', 'limits', 'GET']
const west = ['west', 'limits', 'GET']
function observe(p) {
  const events = []
  p.on('request', (req) => {
    const url = new URL(req.url())
    const match = /\/targets\/(east|west)\/(limits|pending|account)$/.exec(url.pathname)
    if (match) events.push([match[1], match[2], req.method()])
  })
  return events
}
const advance = (p) =>
  p.evaluate(() => {
    const now = Date.now
    Date.now = () => now() + 31000
  })
async function install({ page: p }) {
  await p.addInitScript(() => {
    const fetch = window.fetch.bind(window)
    window.readSignals = []
    window.fetch = (url, options) => {
      if (String(url).endsWith('/limits')) window.readSignals.push(options.signal)
      return fetch(url, options)
    }
  })
}
async function retire(p, ctx, logout) {
  const hold = Promise.withResolvers()
  const path = '**/targets/west/limits'
  const next = updated(p, 'west')
  await p.route(path, async (r) => {
    await hold.promise
    await r.fallback()
  })
  try {
    await ctx.open('项目 B')
    await next
    const active = await p.evaluate(() => !window.readSignals.at(-1).aborted)
    if (logout) {
      await p.getByRole('button', { name: /用户账户菜单$/ }).click()
      await p.getByRole('menuitem', { name: '退出登录', exact: true }).click()
      await p.getByRole('heading', { name: '登录工作台', exact: true }).waitFor()
    } else {
      await p.evaluate(() => document.querySelector('#app').__vue_app__.unmount())
    }
    const result = await p.evaluate(() => [
      window.readSignals.at(-1).aborted,
      [localStorage, sessionStorage].some((store) =>
        Object.values(store).some((value) => /fixture-quota|合成额度|2000600000/.test(value)),
      ),
    ])
    return [active, ...result, await count(p)]
  } finally {
    hold.resolve()
  }
}
export async function exercise(workbench) {
  const initial = 'W20-052',
    back = 'W20-053',
    refresh = 'W20-054',
    scoped = 'W20-058',
    leave = 'W20-069',
    disposed = 'W20-070'
  await workbench(async (ctx) => {
    const { page: p, open, versions, created, a, publish, statusFilter, commandWrites, settingsWrites } = ctx
    const events = observe(p)
    const good = routed(p, /额度 75% · 60%/)
    const other = routed(p, /额度 30% · 60%/)
    await open()
    await good.waitFor()
    const first = events.findIndex(([, path]) => path === 'limits')
    check(
      initial,
      [
        trace(events),
        events
          .slice(first + 1)
          .some(([target, route, method]) => target === 'east' && route === 'pending' && method === 'GET'),
        await count(p),
        commandWrites,
        settingsWrites,
      ],
      [[east], true, 1, [], []],
    )
    await open('辅助项目')
    await good.waitFor()
    check(scoped, [trace(events), await count(p)], [[east], 1])
    await open('项目 B')
    await other.waitFor()
    check(scoped, [trace(events), await good.count()], [[east, west], 0])
    await open()
    await good.waitFor()
    check(scoped, [trace(events), await other.count(), settingsWrites], [[east, west], 0, []])
    await advance(p)
    const next = updated(p, 'east')
    versions.east.revision++
    publish()
    const read = await next
    check(
      refresh,
      [read.method(), trace(events), await good.isVisible(), commandWrites],
      ['GET', [east, west, east], true, []],
    )
    created.push({
      target: 'east',
      archived: true,
      thread: { ...a, id: 'history-only', title: '历史示例', attached: false, status: 'notLoaded' },
    })
    await statusFilter.selectOption('archived')
    await open('历史示例')
    check(back, [await count(p), trace(events)], [0, [east, west, east]])
    await advance(p)
    await statusFilter.selectOption('all')
    await open()
    await good.waitFor()
    check(
      back,
      [trace(events), await other.count(), commandWrites, settingsWrites],
      [[east, west, east, east], 0, [], []],
    )
  })
  for (const [id, logout] of [
    [disposed, false],
    [leave, true],
  ]) {
    await workbench(
      async (ctx) => {
        const { page: p, open, commandWrites, settingsWrites } = ctx
        await open()
        await routed(p, /额度 75%/).waitFor()
        const evidence = await retire(p, ctx, logout)
        check(id, [evidence, commandWrites, settingsWrites], [[true, true, false, 0], [], []])
      },
      {},
      install,
    )
  }
}
