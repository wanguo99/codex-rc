// INT-046 only. The page owns one H045 interceptor. The independent context-level
// write guard stays installed, including while this handler is being drained.
export async function restricted(page, url, deny, exercise) {
  let selected, fault
  const failure = Promise.withResolvers()
  const intercept = async (route) => {
    try {
      const request = route.request()
      if (request.method() === 'GET') selected ??= request
      await deny(route)
    } catch (error) {
      fault ??= error
      failure.reject(error)
      // A transport failure before fulfill must also settle Playwright's handler.
      try {
        await route.abort()
      } catch (abortError) {
        fault = new AggregateError([fault, abortError])
      }
    }
  }
  const run = async () => {
    await page.route(url, intercept)
    await exercise((response) => !!selected && response.request() === selected)
  }
  try {
    await Promise.race([failure.promise, run()])
  } finally {
    await page.unrouteAll({ behavior: 'wait' })
    if (fault) throw fault
  }
}

export async function preview({
  page,
  view,
  input,
  api,
  scope,
  reads,
  ids,
  signal,
  deny,
  denied,
  check,
  record,
}) {
  const url = api + 'targets'
  const readOnly = () =>
    !ids.length && reads.filter((r) => r.url() === scope.path + '/details?section=goal').length === 1
  const verified = async (response, manageable) => {
    const row = (await response.json()).items.find((item) => item.id === scope.target)
    return (
      response.ok() &&
      response.headers()['x-rc-stub'] !== 'true' &&
      response.request().method() === 'GET' &&
      response.url() === url &&
      row?.manageable === manageable &&
      row.connectionState === 'online'
    )
  }
  const counts = { denied: 0, unrelated: 0, restored: 0, goalReads: 0, writes: 0 }
  try {
    await restricted(page, url, deny, async (selected) => {
      const [reply] = await Promise.all([
        page.waitForResponse((response) => {
          if (selected(response)) return true
          if (response.url() === url) counts.unrelated++
          return false
        }),
        signal('default'),
      ])
      check(
        'INT.goal.unmanageable',
        denied() > 0 && (await verified(reply, false)),
        '所选请求确已交付在线且不可管理的合成目标',
      )
      await view.waitFor({ state: 'hidden' })
      check(
        'INT.goal.dismissed',
        !(await view.isVisible()) && !(await input.isVisible()) && readOnly(),
        '任务目标与编辑框不再可见，未另读目标或派发操作',
      )
    })
    // Do not match the tail of an earlier GET. Observe a fresh, unmodified
    // request and its own response after both the dismissal and route drain.
    let issued
    const observe = (q) => {
      if (q.url() === url && q.method() === 'GET') issued ??= q
    }
    page.on('request', observe)
    try {
      const [restored, hidden] = await Promise.all([
        page.waitForResponse((r) => !!issued && r.request() === issued),
        signal('default').then(async () => !(await view.isVisible()) && readOnly()),
      ])
      counts.restored = Number(await verified(restored, true))
      check(
        'INT.goal.afterSignal',
        hidden &&
          counts.restored === 1 &&
          !(await view.isVisible()) &&
          !(await input.isVisible()) &&
          readOnly(),
        '新请求返回在线可管理目标，恢复前后均未自行打开或提交目标',
      )
    } finally {
      page.off('request', observe)
    }
  } finally {
    counts.denied = denied()
    counts.goalReads = reads.filter((r) => r.url() === scope.path + '/details?section=goal').length
    counts.writes = ids.length
    record(counts)
  }
}

// The initial wait used to be held without a rejection handler while logging in.
// A login failure could then produce an unhandled rejection during browser.close().
export async function startPeer(page, origin, api, login) {
  const [response, session] = await Promise.all([
    page.waitForResponse((r) => r.url() === api + 'targets' && r.request().method() === 'GET'),
    page.goto(origin).then(login),
  ])
  const { items } = await response.json()
  if (
    !response.ok() ||
    response.headers()['x-rc-stub'] === 'true' ||
    items?.length !== 1 ||
    items[0].connectionState !== 'online' ||
    items[0].manageable !== true
  ) {
    throw Error('unverified initial target')
  }
  return [items[0], session]
}

// Count requests by object identity. The four HTTP responses include the two
// intentionally refused submissions. Only two reach the synthetic native target.
export function tracePeers(record) {
  let sequence = 0
  const requests = new Map()
  const counts = { replies: 0, events: 0 }
  return (page) => {
    page.on('websocket', (socket) => {
      socket.on('framereceived', ({ payload }) => {
        if (JSON.parse(payload).type === 'targets.changed') {
          counts.events++
          counts.latestEvent = ++sequence
          record(counts)
        }
      })
    })
    page.on('request', (q) => {
      if (q.method() !== 'POST' || !q.url().endsWith('/responses')) return
      const suffix = ['A', 'B', 'C', 'D'][requests.size]
      if (!suffix) {
        counts.extra = 1
        record(counts)
        return
      }
      requests.set(q, suffix)
      counts['sent' + suffix] = ++sequence
      record(counts)
    })
    page.on('response', (r) => {
      const suffix = requests.get(r.request())
      if (!suffix) return
      counts.replies++
      counts['status' + suffix] = r.status()
      counts['reply' + suffix] = ++sequence
      counts['events' + suffix] = counts.events
      record(counts)
    })
  }
}
