import { check } from './check.mjs'
export async function cacheLimit(page) {
  const result = await page.evaluate(async () => {
    const { useTerminalReports } = await import('/src/application/queries/useTerminalReports.ts')
    const { createApp, h, ref } = window.Vue
    const versions = ref({ target: { epoch: 'one' } })
    let reports,
      requests = 0
    const app = createApp({
      setup() {
        reports = useTerminalReports(versions, async () => {
          requests++
          return []
        })
        return () => h('div')
      },
    })
    const root = document.createElement('div')
    document.body.append(root)
    app.mount(root)
    try {
      const scopes = Array.from({ length: 130 }, (_, i) => ({
        target: 'target',
        epoch: 'one',
        threadId: String(i),
        thread: {},
      }))
      const put = (i, confirmedAt) =>
        reports.remember(scopes[i], [{ slot: 1, state: 'active', instance: 'a'.repeat(32), confirmedAt }])
      const seen = () => scopes.flatMap((scope, i) => (reports.read(scope).length ? [i] : []))
      for (let i = 0; i < 128; i++) put(i, 1)
      const first = seen()
      put(0, 2)
      put(128, 3)
      const next = seen()
      // Merely reading all records above must not refresh their write order.
      put(129, 4)
      return [first, next, seen(), reports.read(scopes[0])[0]?.confirmedAt, requests]
    } finally {
      app.unmount()
      root.remove()
    }
  })
  const ids = (first, count) => Array.from({ length: count }, (_, i) => first + i)
  check('W23-035', result, [ids(0, 128), [0, ...ids(2, 127)], [0, ...ids(3, 127)], 2, 0])
}
