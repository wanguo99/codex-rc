import { check } from './check.mjs'

export async function blocked(p, records, id) {
  const status = p.locator('.composer').getByRole('status').filter({ hasText: '操作结果待核对' })
  await status.waitFor()
  check(
    'W21-003',
    [
      await status.getByRole('button', { name: '核对上次操作', exact: true }).isVisible(),
      await p
        .locator('.composer')
        .getByText(/等待原生确认/)
        .count(),
      records.filter((r) => r.operationId === id).map((r) => [r.action, r.state, r.reviewed]),
    ],
    [true, 0, [['settings', 'unknown', false]]],
  )
}

export async function permissions(page) {
  const results = await page.evaluate(async () => {
    const { useOperationHistory } = await import('/src/features/operations/index.ts')
    const output = []
    for (const path of ['load', 'review']) {
      const guards = []
      for (const revoked of ['identity', 'grant']) {
        let identity = true,
          grant = true
        const changes = [],
          calls = []
        const entry = {
          id: 'a'.repeat(32),
          target: 'east',
          threadId: 'sample',
          action: 'message',
          state: 'unknown',
          reviewed: false,
        }
        const journal = {
          operationHistory: () => [],
          pendingOperations: Vue.ref([entry]),
          reviewKnown: () => changes.push('applied'),
        }
        let resume
        const hold = new Promise((resolve) => {
          resume = resolve
        })
        const store = useOperationHistory({
          adapter: {
            readOperationHistory(target, spec) {
              calls.push([target, spec.operationId])
              return hold
            },
            reviewOperation(r) {
              calls.push([r.target, r.id])
              return hold
            },
          },
          lifecycle: journal,
          commands: { ...journal, records: Vue.ref([]), refresh: () => changes.push('refresh') },
          selected: Vue.ref(null),
          authorizedOperationTarget: (t) => t === 'east' && grant,
          identityCurrent: () => identity,
          writeReady: () => identity,
          schedule: () => changes.push('schedule'),
        })
        const signal = new AbortController().signal
        const task =
          path === 'load'
            ? store.loadOperationHistory(entry.target, { operationId: entry.id }, signal)
            : store.reviewHistoryOperation(entry, signal)
        if (revoked === 'identity') identity = false
        else grant = false
        const result = { ...entry, reviewed: true }
        resume(path === 'load' ? { items: [result], nextCursor: null } : result)
        const rejected = await task.then(
          () => false,
          (error) => /连接或登录身份已变化/.test(error.message),
        )
        guards.push([calls, rejected, changes, entry.reviewed])
      }
      output.push(guards)
    }
    return output
  })
  const expected = Array.from({ length: 2 }, () => [[['east', 'a'.repeat(32)]], true, [], false])
  check('W21-074', results[0], expected)
  check('W21-075', results[1], expected)
}

export async function control(page, seen) {
  check('W21-163', seen.slice(0, 4), [
    ['first+', true, null, ''],
    ['first- second+', true, null, ''],
    ['first- second+', true, null, ''],
    ['first- second+', false, 'second', ''],
  ])
  check('W21-165', seen.slice(4, 7), [
    ['first- second+ third+', true, null, ''],
    ['first- second+ third-', false, null, ''],
    ['first- second+ third-', false, null, ''],
  ])
  check('W21-166', seen[7], ['first- second+ third- third+', true, null, ''])
  check('W21-164', seen.slice(8, 10), Array(2).fill(['first- second+ third- third-', false, null, '']))
  check('W21-167', seen.slice(10), [
    ['first- second+ third- third- fourth+', true, null, ''],
    ['first- second+ third- third- fourth-', false, null, ''],
  ])
  const snapshot = await page.evaluate(async () => {
    const { ApiV2Adapter } = await import('/src/adapters/v2/workspace.ts')
    const { bindSessionDevice } = await import('/src/adapters/http/client.ts')
    bindSessionDevice('synthetic')
    const owner = { target: 'east', threadId: 'active', epoch: 'current' }
    const thread = {
      id: 'active',
      title: 'Synthetic',
      cwd: '/fixture',
      flags: [],
      pendingCount: 0,
      needsAttention: false,
      canSend: true,
    }
    const receipt = {
      targetId: 'east',
      threadId: 'active',
      operationId: '1'.repeat(32),
      action: 'message',
      state: 'confirmed',
      reviewed: false,
    }
    const responses = {
      '/api/v2/targets': {
        items: [{ id: 'east', connectionState: 'online', configRevision: 3, manageable: true }],
      },
      '/api/v2/targets/east/operations?threadId=active': {
        items: [receipt, { ...receipt, targetId: 'west' }, { ...receipt, threadId: 'old' }],
      },
      '/api/v2/targets/east/threads/active/control': { targetId: 'east', epoch: 'current', thread },
    }
    const original = window.fetch
    const calls = []
    let first
    window.fetch = async (input, options) => {
      const url = new URL(input.url ?? input, location.href)
      const key = url.pathname + url.search
      calls.push([options.method, key])
      await Promise.resolve()
      first ??= calls.length
      return Response.json(responses[key] ?? {}, { status: responses[key] ? 200 : 404 })
    }
    try {
      const result = await new ApiV2Adapter().readCommandControl(owner, new AbortController().signal)
      return [
        first,
        calls.sort(),
        result.thread.id,
        result.targetRevision,
        result.permitted,
        result.operations.map((r) => r.id),
      ]
    } finally {
      window.fetch = original
      bindSessionDevice(null)
    }
  })
  check('W21-098', snapshot, [
    3,
    [
      ['GET', '/api/v2/targets'],
      ['GET', '/api/v2/targets/east/operations?threadId=active'],
      ['GET', '/api/v2/targets/east/threads/active/control'],
    ],
    'active',
    3,
    true,
    ['1'.repeat(32)],
  ])
}

export function waves(result) {
  // Each column is the same pending operation across the four bounded rounds.
  for (const [id, column, subject] of [
    ['W21-102', 0, 'message-id'],
    ['W21-102', 1, 'answer-id'],
    ['W21-103', 2, 'single-id'],
    ['W21-104', 3, ['batch-1', 'item-a', 'item-b']],
  ]) {
    const readings = result.waves.map((wave, i) => [
      wave[column],
      result.reads[i * 4 + column],
      result.timeout[i * 4 + column],
    ])
    check(
      id,
      [readings, result.extra, result.canceled, result.waiting],
      [[1000, 3000, 8000, 20000].map((delay) => [delay, subject, 12000]), 0, 16, [2, 3]],
    )
  }
}

export async function thread(p, row, id) {
  check(
    'W21-148',
    [
      await p.getByLabel('仅当前会话', { exact: true }).isChecked(),
      await p.evaluate(() => requests.slice(-2)),
      await row.getByText('other', { exact: true }).isVisible(),
    ],
    [false, [{ operationId: id }, { operationId: id }], true],
  )
}

export function batch(result) {
  for (const [id, key, pending, reviewed] of [
    ['W21-151', 'pending', true, false],
    ['W21-152', 'absent', true, false],
    ['W21-153', 'skipped', false, false],
    ['W21-154', 'reviewed', false, true],
  ]) {
    const column = result.reads.indexOf('batch-' + key)
    check(id, [result.reports[column], result.pending.includes(key)], [['unknown', reviewed], pending])
  }
}

export async function dismiss(mode, panel, trigger, item, writes, evidence) {
  const id = { backdrop: 'W21-170', close: 'W21-171' }[mode]
  check(
    id,
    [await panel.count(), await trigger.isVisible(), item.reviewed, writes, evidence],
    [0, true, false, [], []],
  )
}

export async function late(p, panel, row, record, posts, review) {
  check(
    'W21-172',
    [
      await p.evaluate(() => [window.reviewDeadline.reason.name, window.reviewRequests]),
      await panel.getByRole('alert').innerText(),
      await row.locator('span').innerText(),
      record.reviewed,
      posts,
      await review.isEnabled(),
    ],
    [
      [
        'TimeoutError',
        [
          ['GET', true],
          ['POST', false],
        ],
      ],
      '连接或登录身份已变化。',
      '结果未知',
      true,
      1,
      true,
    ],
  )
}

export async function refreshed(panel, row, review, posts, writes) {
  check(
    'W21-173',
    [
      await row.locator('span').innerText(),
      await panel.getByRole('alert').count(),
      await review.count(),
      posts,
      writes,
    ],
    ['结果未知 · 已人工核对', 0, 0, 1, []],
  )
}

export async function selected(selection, posts, composer) {
  check(
    'W21-174',
    [
      posts.length,
      !!posts[0],
      selection,
      await composer.getByRole('button', { name: '核对操作', exact: true }).isDisabled(),
    ],
    [1, true, ['all', posts[0], posts[0]], true],
  )
}
