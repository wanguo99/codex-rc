  // The reference in each fetch closure survives queuing and concurrent same-URL reads.
  // Keep only a reviewed frame's column. Never export URLs, request bodies or full stacks.
  const requests = []
  let event = 0
  const stamp = () => ++event
  function observeRead(args, row) {
    if (!scope || (args[1]?.method ?? 'GET') !== 'GET' || typeof args[0] !== 'string') return
    const url = new URL(args[0], location.href)
    const path = url.origin + url.pathname
    if (!path.startsWith(scope.base + '/')) return
    const kind = path === scope.selected + '/control' ? 'H086'
      : path === scope.selected + '/interactions' ? 'H091'
      : path === scope.base + '/operations' && url.searchParams.get('threadId') === scope.thread ? 'H067'
      : path === scope.base + '/threads' ? 'H080'
      : path === scope.base + '/pending' ? 'H070' : 'other'
    const before = Error.stackTraceLimit
    let frame = 0
    try {
      Error.stackTraceLimit = 36
      const stack = new Error().stack || ''
      for (const line of stack.split('\n')) {
        const tail = line.split('/assets/' + profile.asset + ':2:')[1]
        if (!tail) continue
        const column = Number.parseInt(tail, 10)
        if (profile.spans.some(([lo, hi]) => column >= lo && column < hi)) {
          frame = column
          break
        }
      }
    } finally {
      Error.stackTraceLimit = before
    }
    const record = { start: stamp(), kind, frame, sent: stats.sentSizes.length, choices: tracking.counters.choices }
    requests.push(record)
    if (row) record.ordinal = tracking.counters.reads.indexOf(row)
    return record
  }
  gate.inspect = () => {
    const button = document.querySelector('.attachment-upload-toggle')
    return {
      toggle: !button ? 'absent' : button.matches(':enabled') ? 'enabled' : 'disabled',
      requests: requests.map(record => {
        const item = {...record}
        if (record.ordinal !== undefined) {
          item.paired = tracking.counters.reads[record.ordinal].paired
          delete item.ordinal
        }
        return item
      }),
    }
  }
