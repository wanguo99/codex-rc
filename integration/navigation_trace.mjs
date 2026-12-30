  const fields = ['control', 'operations', 'targets', 'limits']
  const mark = (index, key) => {
    const name = 'trace_' + fields[index] + '_' + key
    events[name] = (events[name] ?? 0) + 1
  }
  for (const name of fields)
    for (const k of ['requested', 'responded', 'ok', 'failed', 'earlierResponse', 'earlierFailure'])
      events['trace_' + name + '_' + k] = 0
  events.trace_navigation = 0
  events.trace_cancelled = 0
  const issued = (q) => {
    if (q.isNavigationRequest() && q.frame() === page.mainFrame()) events.trace_navigation++
    if (fresh.has(q)) mark(urls.indexOf(q.url()), 'requested')
  }
  const returned = (r) => {
    if (!started) return
    const q = r.request()
    if (q.isNavigationRequest() && r.status() === 204) events.trace_cancelled++
    const index = urls.indexOf(q.url())
    if (index < 0 || q.method() !== 'GET') return
    if (!fresh.has(q)) return mark(index, 'earlierResponse')
    mark(index, 'responded')
    if (r.ok()) mark(index, 'ok')
  }
  const stopped = (q) => {
    const index = urls.indexOf(q.url())
    if (started && index >= 0 && q.method() === 'GET')
      mark(index, fresh.has(q) ? 'failed' : 'earlierFailure')
  }
  page.on('request', issued)
  page.on('response', returned)
  page.on('requestfailed', stopped)
