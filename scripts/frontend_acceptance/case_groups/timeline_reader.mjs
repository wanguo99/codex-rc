import { check } from './check.mjs'

export async function detail(summary, index) {
  const id = ['W12-102', 'W12-103', 'W12-104', 'W12-105'][index]
  const opened = index % 2 === 0
  const state = await summary.evaluate((el) => {
    const d = el.closest('details')
    return [
      d.open,
      d.innerText.includes('模拟繁忙'),
      d.textContent.includes('模拟繁忙'),
      el === document.activeElement,
    ]
  })
  check(id, state, [opened, opened, true, true])
}

export async function queue(p, kind, after) {
  const [id, n, path] = {
    older: ['W12-073', 2, ['older', false]],
    latest: ['W12-074', 4, [null, false]],
    gap: ['W12-075', 6, [null, true]],
  }[kind]
  const [busy, length, last, aborted] = await p.evaluate(() => {
    const r = window.requests.at(-1)
    return [
      window.reader.busy.value,
      window.requests.length,
      [r.q.cursor ?? null, r.q.singleAttempt],
      r.signal.aborted,
    ]
  })
  check(id, [busy, length, last, aborted], [true, n + Number(after), after ? path : [null, false], false])
}

export async function entry(p) {
  const path = '**/api/v2/targets/demo/threads/thread/transcript?*',
    requests = []
  const base = {
    targetId: 'demo',
    epoch: 'view',
    threadId: 'thread',
    turns: [
      { id: 'turnA', items: [{ type: 'agentMessage', id: 'first', text: '读取测试' }] },
      { id: 'turnB', status: 'completed', items: [] },
    ],
    nextCursor: 'next',
  }
  const invalid = [
    { targetId: 'other' },
    { epoch: 'previous' },
    { threadId: 'another' },
    { turns: null },
    { turns: [{ id: 'bad', items: [{}] }] },
    { nextCursor: 7 },
  ]
  let data = base
  await p.route(path, (r) => {
    const url = new URL(r.request().url())
    requests.push([r.request().method(), url.searchParams.get('archived'), url.searchParams.has('cursor')])
    return r.fulfill({ json: data })
  })
  await p.evaluate(async () => {
    const { ApiV2Adapter } = await import('/src/adapters/v2/workspace.ts')
    const { bindSessionDevice } = await import('/src/adapters/http/client.ts')
    bindSessionDevice('reader-fixture')
    window.readerAdapter = new ApiV2Adapter()
  })
  for (const [id, archived] of [
    ['W12-067', false],
    ['W12-068', true],
  ]) {
    const read = () =>
      p.evaluate(async (archived) => {
        try {
          return await window.readerAdapter.readTranscript(
            window.scope,
            { archived },
            new AbortController().signal,
          )
        } catch (e) {
          return e.message
        }
      }, archived)
    data = base
    const page = await read()
    check(id, page, {
      turns: [{ ...base.turns[0], status: 'unknown' }, base.turns[1]],
      nextCursor: 'next',
      prefetchOlder: false,
    })
    check(id, requests.at(-1), ['GET', String(archived), false])
    const errors = []
    for (const patch of invalid) {
      data = { ...base, ...patch }
      errors.push(await read())
    }
    check(id, errors, [...Array(3).fill('会话连接已变化。'), ...Array(3).fill('会话消息格式不兼容。')])
    await p.evaluate(
      async ({ archived, page }) => {
        window.archived.value = archived
        void window.load('open')
        await window.finish(page)
      },
      { archived, page },
    )
    check(
      id,
      await p.evaluate(() => {
        const { q } = window.requests.at(-1)
        return [
          q.archived,
          q.cursor ?? null,
          window.reader.transcript.value.turns.map((t) => t.status),
          document.querySelector('p').textContent,
        ]
      }),
      [archived, null, ['unknown', 'completed'], '读取测试'],
    )
  }
  check('W12-068', requests.length, 14)
}

export async function expired(p) {
  const id = 'W12-093'
  check(
    id,
    await p.evaluate(() => [
      window.counters,
      window.reader.busy.value,
      window.reader.retryHistory.value != null,
    ]),
    [{ expired: 1, denied: 0, seen: 0 }, false, false],
  )
}
export async function denied(p) {
  const id = 'W12-095'
  check(
    id,
    await p.evaluate(() => [
      window.counters,
      window.reader.selected.value,
      !!window.reader.transcript.value,
      window.reader.busy.value,
    ]),
    [{ expired: 1, denied: 1, seen: 0 }, null, false, false],
  )
}
export async function busy(p) {
  const busy = 'W12-100',
    retry = 'W12-106'
  check(
    busy,
    await p.evaluate(() => [
      window.reader.error.value,
      window.reader.historyDetail.value,
      window.requests.length,
      typeof window.reader.retryHistory.value,
    ]),
    ['历史读取繁忙，请稍后重试', '模拟拒绝', 3, 'function'],
  )
  const repeated = await p.evaluate(() => {
    window.reader.retryHistory.value()
    const { q } = window.requests.at(-1)
    return [window.reader.busy.value, window.requests.length, q.cursor ?? null, q.singleAttempt]
  })
  check(retry, repeated, [true, 4, null, true])
  await p.evaluate(() =>
    window.finish({
      turns: [
        {
          id: 'retry',
          status: 'completed',
          items: [{ id: 'reply', type: 'agentMessage', text: '首屏重试完成' }],
        },
      ],
      nextCursor: null,
    }),
  )
  check(
    retry,
    await p.evaluate(() => [
      window.reader.busy.value,
      !!window.reader.retryHistory.value,
      window.reader.error.value,
      document.querySelector('p').textContent,
    ]),
    [false, false, '', '首屏重试完成'],
  )
}

export async function bridge(p) {
  const id = 'W12-089'
  const before = await p.evaluate(() => window.requests.length)
  const reading = await p.evaluate(async () => {
    const r = window.reader
    r.clearLive()
    r.acceptLive({ scope: window.scope, reset: true, resetReason: 'reattach', turns: [] })
    await window.Vue.nextTick()
    return [window.requests.length, r.gaps.value.size]
  })
  check(id, reading, [before, 0])
  const result = await p.evaluate(async () => {
    const r = window.reader
    const live = {
      id: 'stream',
      status: 'inProgress',
      items: [{ id: 'reply', type: 'agentMessage', text: '实时回复' }],
    }
    r.acceptLive({ scope: window.scope, reset: false, turns: [live] })
    await window.Vue.nextTick()
    const { q } = window.requests.at(-1)
    const state = [r.gaps.value.size, q.singleAttempt, q.cursor ?? null]
    const turn = (id) => ({ id, status: 'completed', items: [{ id, type: 'agentMessage', text: id }] })
    await window.finish({ turns: [turn('turn'), turn('middle'), live], nextCursor: 'old' })
    return [...state, window.requests.length, r.gaps.value.size, r.transcript.value.turns.map((t) => t.id)]
  })
  check(id, result, [1, true, null, before + 1, 0, ['turn', 'middle', 'stream']])
}
