import { check } from './check.mjs'

export async function empty(p, scan, west) {
  const prompt = p.getByText('暂无连接可用，请前往连接管理配置。', { exact: true })
  const add = p.locator('.connections-empty').getByRole('button', { name: '添加 Codex 设备' })
  check(
    'W08-004',
    [
      await prompt.isVisible(),
      await add.isEnabled(),
      await scan.isDisabled(),
      await p.locator('.thread-row').count(),
      west,
    ],
    [true, true, true, 0, []],
  )
}
// Run the success case in its own verified catalog. The original partial
// scan deliberately schedules a separate recovery read, which can arrive
// between attaching this observer and the next button activation.
export async function rescan(workbench, fixed, more, scan, pageOf) {
  await workbench(async ({ page: p, commandWrites, lifecycleWrites }) => {
    await more(p).waitFor()
    const calls = []
    const onRequest = (request) => {
      const match = /\/targets\/(east|west)\/(scan|active-threads|threads)$/.exec(
        new URL(request.url()).pathname,
      )
      if (match) calls.push([match[1], request.method() + ' ' + match[2]])
    }
    p.on('request', onRequest)
    try {
      const [east, west] = await Promise.all([pageOf(p, 'east'), pageOf(p, 'west'), scan(p).click()])
      const order = (target) => calls.filter(([id]) => id === target).map(([, method]) => method)
      const expected = ['POST scan', 'GET active-threads', 'GET threads']
      check(
        'W08-039',
        [east.ok(), west.ok(), order('east'), order('west'), commandWrites, lifecycleWrites],
        [true, true, expected, expected, [], []],
      )
    } finally {
      p.off('request', onRequest)
    }
  }, fixed)
}
export async function denied(stage, endpoint, code, p, row, commands, life, input) {
  const ids = { 'active-threads': 'W08-033', 'threads?*': 'W08-034' }
  const id = ids[endpoint]
  if (!id) return
  if (stage === 'east') {
    check(id, await input.inputValue(), '东侧未发送')
    return
  }
  if (stage === 'west') {
    check(id, [await input.inputValue(), commands.length, life.length], ['', 0, 0])
    return
  }
  check(
    id,
    [
      code,
      await row('项目 B').count(),
      await row('项目 A').isVisible(),
      await p.evaluate(() => history.state?.codexRcOpenSession),
      commands.length,
      life.length,
    ],
    [endpoint === 'active-threads' ? 403 : 404, 0, true, null, 0, 0],
  )
}
export async function queue(p) {
  const result = await p.evaluate(async () => {
    const { useWorkspaceRuntime } = await import('/src/application/runtime/useWorkspaceRuntime.ts')
    const log = []
    const gates = [Promise.withResolvers(), Promise.withResolvers()]
    const ready = Promise.withResolvers()
    let reads = 0
    const runtime = useWorkspaceRuntime({
      begin: () => log.push('begin'),
      read(signal) {
        const index = reads++
        if (index === 1) ready.resolve()
        signal.addEventListener('abort', () => log.push('abort'), { once: true })
        return gates[index].promise
      },
      release: () => log.push('release'),
      finish(ok) {
        log.push(ok)
      },
      report: () => log.push('error'),
      defer: () => log.push('defer'),
    })
    const first = runtime.refresh()
    await Promise.all([runtime.refresh(), runtime.refresh(), runtime.refresh()])
    const before = reads
    runtime.cancel()
    gates[0].resolve(true)
    await first
    const completed = await Promise.race([
      ready.promise.then(() => true),
      new Promise((resolve) => setTimeout(() => resolve(false), 2000)),
    ])
    runtime.stop()
    gates[1].resolve(true)
    await runtime.refresh()
    return { before, completed, reads, log, active: runtime.active }
  })
  check('W08-030', result, {
    before: 1,
    completed: true,
    reads: 2,
    log: ['begin', 'abort', false, 'begin', 'abort', 'release'],
    active: false,
  })
}
