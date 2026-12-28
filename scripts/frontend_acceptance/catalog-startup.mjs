// Exercise the late initial targets.changed case deterministically. Discovery
// and version reconciliation both finish before the user's scan is measured.
import assert from 'node:assert/strict'
import { EventEmitter, once } from 'node:events'

export function afterCatalog(workbench, run) {
  const connection = new EventEmitter()
  const requests = []
  let first = true
  const holdVersions = () => {
    if (!first) return false
    first = false
    connection.emit('open')
    return true
  }
  const capture = (request) => {
    const path = new URL(request.url()).pathname
    const match = /\/targets\/(east|west)\/(scan|active-threads|threads)$/.exec(path)
    if (match) requests.push({ target: match[1], kind: match[2], request })
  }
  return workbench(
    async (ctx) => {
      const { page, api, controls, publish } = ctx
      async function ready() {
        for (const target of ['east', 'west']) {
          const pageRead = requests.find((r) => r.target === target && r.kind === 'threads')
          const request =
            pageRead?.request ??
            (await page.waitForRequest(
              (r) => new URL(r.url()).pathname === api + '/targets/' + target + '/threads',
            ))
          const response = await request.response()
          assert.ok(response?.ok())
          assert.equal(await response.finished(), null)
        }
        for (const target of ['east', 'west']) {
          const order = requests
            .filter((r) => r.target === target)
            .map((r) => r.request.method() + ' ' + r.kind)
          assert.deepEqual(order, ['GET active-threads', 'GET threads'])
        }
        requests.length = 0
      }
      try {
        if (!controls.eventSocket) await once(connection, 'open', { signal: AbortSignal.timeout(5000) })
        await ready()
        publish()
        await ready()
      } finally {
        page.off('request', capture)
      }

      // A visible composer can precede the selected target's first quota.
      // Count from before selection, including the first read and the refresh
      // after the original 31-second clock advance.
      const limits = []
      const record = (request) => {
        if (new URL(request.url()).pathname === api + '/targets/west/limits') limits.push(request.method())
      }
      // A late WSS refresh must not consume the active-threads 404 and remove
      // the row before the second explicit continuation was even attempted.
      const pages = []
      const continuation = (response) => {
        const url = new URL(response.url())
        if (url.pathname === api + '/targets/west/threads' && url.searchParams.has('cursor'))
          pages.push([response.request().method(), url.searchParams.get('cursor'), response.status()])
      }
      const pagination = () =>
        assert.deepEqual(pages, [
          ['GET', 'older', 200],
          ['GET', 'older', 404],
        ])
      page.on('request', record)
      page.on('response', continuation)
      try {
        const quota = async (count) => {
          await page.getByRole('button', { name: /额度 30% · 60%/ }).waitFor()
          await page.getByRole('button', { name: '扫描会话', exact: true, disabled: false }).waitFor()
          assert.deepEqual(limits, Array(count).fill('GET'))
        }
        await run(ctx, { quota, pagination })
      } finally {
        page.off('request', record)
        page.off('response', continuation)
      }
    },
    { holdVersions },
    ({ page }) => page.on('request', capture),
  )
}
