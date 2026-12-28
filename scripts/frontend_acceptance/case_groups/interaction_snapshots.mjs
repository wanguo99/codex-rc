import { check } from './check.mjs'

export async function projection(p) {
  const row = await p.evaluate(async () => {
    const { store, pending, index, data, selected, row, respond, draft, state } = window.make()
    const west = { ...index(7, [{ ...row, pendingKeys: ['west-key'] }]), target: 'west', epoch: 'w1' }
    pending.value = [index(3), west]
    const fields = (r) => [r.target, r.epoch, r.threadId, r.revision, r.pendingKeys]
    const all = store.visiblePending.value.map(fields)
    const picked = [fields(store.selectedPending.value)]
    selected.value = { target: 'west', epoch: 'w1', threadId: 't' }
    picked.push(fields(store.selectedPending.value))
    const current = await draft()
    current.values.q = '继续核对'
    data.result = 'awaiting_confirmation'
    await respond()
    data.notify = false
    pending.value = [index(4), west]
    await window.Vue.nextTick()
    const muted = [
      store.visiblePending.value.length,
      store.pendingOutsideList.value.length,
      !!store.selectedPending.value,
    ]
    const retained = store.pendingSources.value.map((s) => [
      s.scope.target,
      s.scope.epoch,
      s.scope.threadId,
      s.revision,
      s.keys,
    ])
    return { all, picked, muted, retained, state: state() }
  })
  const east = ['east', 'e1', 't', 3, ['item']],
    west = ['west', 'w1', 't', 7, ['west-key']]
  check('W18-721', row.all, [east, west])
  check('W18-722', row.muted, [0, 0, false])
  check('W18-723', row.picked, [east, west])
  check(
    'W18-724',
    [row.retained, row.state],
    [[['east', 'e1', 't', 4, ['item']], west], 'awaiting_confirmation'],
  )
}

export async function eligibility(p) {
  const result = await p.evaluate(() => {
    const read = (change) => {
      const model = window.make()
      change(model)
      return model.store.interactionStatus(model.scope)
    }
    return {
      offline: read(({ environments }) => (environments.value[0].connection = 'offline')),
      write: read(({ data }) => (data.write = false)),
      checking: read(({ pending }) => (pending.value[0].complete = false)),
      forbidden: read(({ environments }) => (environments.value[0].manageable = false)),
      newer: read(({ versions }) => (versions.value.east.epoch = 'e2')),
      ready: read(() => {}),
      resolved: read(({ pending, index }) => (pending.value = [index(2, [])])),
    }
  })
  check('W18-725', result.offline, 'waiting')
  check('W18-726', result.write, 'waiting')
  check('W18-727', result.checking, 'waiting')
  check('W18-728', result.forbidden, 'gone')
  check('W18-729', result.newer, 'gone')
  check('W18-730', result.ready, 'ready')
  check('W18-731', result.resolved, 'done')
}

export async function drafts(p, actual) {
  const rows = Object.fromEntries(actual.map(([name, ...row]) => [name, row]))
  const same = [true, true, '模拟草稿', null, '可选', true]
  const empty = [false, false, null, null, null, false]
  check('W18-732', rows.same, same)
  check('W18-733', rows.token, same)
  check('W18-734', rows.text.slice(0, 3), [false, false, null])
  check('W18-735', rows.noAnswerVersion, empty)
  check('W18-736', rows.text, [false, false, null, '模拟草稿', null, true])
  check('W18-737', rows.change, empty)
  check('W18-738', rows.secret, empty)
  check('W18-739', [rows.option, rows.fixed], [empty, empty])
  const beforeInvalid = await p.evaluate(async () => {
    const { data, draft, store } = window.make()
    data.query.contextIncomplete = true
    const old = await draft()
    old.values.q = '不可复用'
    data.query = { ...data.query, contextIncomplete: false, contextVersion: 'd'.repeat(64) }
    const current = await draft()
    return [current === old, !!current.reusable, !!current.values.q, store.hasAnswerDraft()]
  })
  check('W18-740', [rows.invalid, beforeInvalid], [empty, [false, false, false, false]])
  check('W18-741', rows.method, empty)
  check('W18-745', [rows.same.at(-1), rows.text.at(-1), rows.option.at(-1)], [true, true, false])
}

export async function cleanup(p) {
  const state = await p.evaluate(async () => {
    const { store, draft } = window.make()
    const row = await draft()
    row.values.q = '临时草稿'
    let cleared = 0
    store.interactionDock.value = { isDelivering: () => false, clear: () => cleared++ }
    store.closeInlineInteraction('item')
    const before = [!!store.activeInteraction.value, store.hasAnswerDraft()]
    store.clearInteractionPresentation()
    return [before, !!store.activeInteraction.value, store.hasAnswerDraft(), cleared]
  })
  check('W18-744', state, [[false, true], true, false, 1])
}

export async function detail(p, found) {
  check('W18-742', found.uncertain, ['awaiting_confirmation', true, 'waiting'])
  check('W18-743', found.done, [null, false, 'done'])
  check('W18-750', found.states[3], [true, true, false, true, false])
  check('W18-751', found.states[4], [true, true, true, true, true])
  const complete = await p.evaluate(async () => {
    const { read, data } = window.make()
    const view = await read()
    return [
      Array.from(view.drafts.keys()),
      view.pending.map((r) => r.key),
      view.permitted,
      view.messagePermitted,
      view.complete,
      view.blocked,
      data.sent.length,
    ]
  })
  check('W18-752', complete, [['item'], ['item'], true, true, true, false, 0])
}

export async function wire(p) {
  const result = await p.evaluate(async () => {
    const { bindSessionDevice } = await import('/src/adapters/http/client.ts')
    const { ApiV2Adapter } = await import('/src/adapters/v2/workspace.ts')
    const adapter = new ApiV2Adapter()
    const ref = { target: 'east', epoch: 'e1', threadId: 't' }
    const base = '/api/v2/targets/east/threads/t'
    const urls = {
      details: base + '/interactions',
      control: base + '/control',
      operations: '/api/v2/targets/east/operations?threadId=t',
      targets: '/api/v2/targets',
    }
    const original = window.fetch
    async function run(mode) {
      const calls = []
      const gate = Promise.withResolvers()
      const thread = {
        id: 't',
        title: '示例',
        cwd: '/example',
        flags: [],
        pendingCount: 0,
        needsAttention: false,
        canSend: true,
      }
      const view = { targetId: ref.target, threadId: ref.threadId, epoch: ref.epoch }
      window.fetch = async (path, init) => {
        const key = Object.keys(urls).find((k) => urls[k] === path)
        calls.push(init.method === 'GET' ? key : 'unexpected')
        if (key === 'details') {
          await gate.promise
          return Response.json({
            ...view,
            threadId: mode === 'wrong' ? 'another' : 't',
            pending: [],
            attached: true,
            pendingUncertain: false,
            needsAttention: false,
          })
        }
        if (key === 'control')
          return Response.json({
            ...view,
            thread: mode === 'changed' ? { ...thread, id: 'another' } : thread,
          })
        if (key === 'operations') return Response.json({ items: [{ targetId: 'elsewhere', threadId: 't' }] })
        if (key === 'targets')
          return Response.json({
            items: [
              { id: 'west', manageable: true, connectionState: 'online' },
              {
                id: 'east',
                manageable: mode !== 'forbidden',
                connectionState: mode === 'offline' ? 'offline' : 'online',
              },
            ],
          })
        throw Error('unexpected fixture request')
      }
      const outcome = adapter.readInteractions(ref, new AbortController().signal).then(
        (v) => [v.permitted, v.messagePermitted, v.operations.length],
        () => false,
      )
      await new Promise((done) => setTimeout(done, 0))
      const before = calls.slice()
      gate.resolve()
      return [before, await outcome, calls.slice()]
    }
    try {
      bindSessionDevice('fixture', true)
      return {
        ok: await run('ok'),
        wrong: await run('wrong'),
        changed: await run('changed'),
        forbidden: await run('forbidden'),
        offline: await run('offline'),
      }
    } finally {
      window.fetch = original
      bindSessionDevice(null)
    }
  })
  const parallel = ['details', 'operations', 'targets']
  const checked = [...parallel, 'control']
  check('W18-746', [result.wrong[1], result.wrong[2].sort()], [false, parallel])
  check(
    'W18-747',
    [result.ok[2].at(-1), result.changed[1], result.changed[2].length],
    ['control', false, checked.length],
  )
  check('W18-748', [result.ok[0].sort(), result.ok[1]], [parallel, [true, true, 0]])
  check(
    'W18-749',
    [result.forbidden[0].sort(), result.forbidden[1], result.offline[1]],
    [parallel, [false, false, 0], [false, false, 0]],
  )
}
