import { assert, button, component, test } from './harness.mjs'
import { gone, workbench } from './workbench.mjs'

test('同设备正常复核保留在途读取，失效后即使重绑原设备依然丢弃旧代次内容', async (t) => {
  const p = await component(t)
  const report = await p.evaluate(async () => {
    const api = await import('/src/api.ts')
    api.bindSessionDevice('sample')
    const observed = []
    for (const mode of ['same', 'replace', 'restore', 'same-json', 'restore-json', 'cancel-json']) {
      const abort = new AbortController()
      const bind = () => {
        if (mode === 'replace') api.bindSessionDevice('other')
        else if (mode.startsWith('restore')) {
          api.bindSessionDevice(null, true)
          api.bindSessionDevice('sample')
        } else if (mode === 'cancel-json') abort.abort('原读取已撤销')
        else api.bindSessionDevice('sample')
      }
      api.bindSessionDevice('sample')
      window.fetch = async () => {
        if (!mode.endsWith('json')) bind()
        return {
          ok: true,
          status: 200,
          json: async () => {
            if (mode.endsWith('json')) bind()
            return { value: mode }
          },
        }
      }
      observed.push(
        await api
          .request('/api/v2/targets', undefined, 'GET', abort.signal)
          .then((v) => v.value)
          .catch((e) => e.status ?? e),
      )
    }
    return observed
  })
  // CHECK late-sync-rebind
  assert.deepEqual(report.slice(0, 3), ['same', 409, 409])
  // CHECK late-sync-body
  assert.deepEqual(report.slice(3), ['same-json', 409, '原读取已撤销'])
})

test('读取和更新检查、安装逐次清理信号和计时，读取中止与写入中断分开呈现', async (t) => {
  const p = await component(t)
  const results = await p.evaluate(async () => {
    const api = await import('/src/api.ts')
    api.bindSessionDevice('sample')
    api.bindMutationReadiness(() => true)
    const { setTimeout: set, clearTimeout: clear } = window
    const report = []
    try {
      for (const [verb, action, outcome] of [
        ['GET', null, 'complete'],
        ['GET', null, 'cancel'],
        ['GET', null, 'invalid'],
        ['POST', 'check', 'complete'],
        ['POST', 'install', 'cancel'],
        ['POST', 'check', 'invalid'],
      ]) {
        const listeners = new Set(),
          timers = new Set()
        window.setTimeout = (_, ms) => {
          timers.add(ms)
          return ms
        }
        window.clearTimeout = (id) => timers.delete(id)
        const parent = new AbortController()
        const { signal } = parent
        const add = signal.addEventListener.bind(signal),
          remove = signal.removeEventListener.bind(signal)
        signal.addEventListener = (key, handler, opt) => {
          if (key === 'abort') listeners.add(handler)
          add(key, handler, opt)
        }
        signal.removeEventListener = (key, handler, opt) => {
          if (key === 'abort') listeners.delete(handler)
          remove(key, handler, opt)
        }
        let before,
          dispatched = 0
        window.fetch = async (_, options) => {
          dispatched++
          before = [[...timers], listeners.size, signal !== options.signal]
          if (outcome === 'cancel') {
            parent.abort('主动退出')
            throw options.signal.reason
          }
          return new Response(outcome === 'invalid' ? 'invalid' : '{}')
        }
        const result = await api
          .request(
            action ? '/api/v2/admin/updates' : '/api/v2/targets',
            action ? { action } : undefined,
            verb,
            signal,
            false,
          )
          .then(() => '完成')
          .catch((e) => e.message ?? e)
        report.push({ before, after: [[...timers], listeners.size], result, dispatched })
      }
    } finally {
      window.setTimeout = set
      window.clearTimeout = clear
    }
    return report
  })
  // CHECK late-sync-cleanup
  assert.ok(
    results.every(
      (x) => x.before[0][0] === 25000 && x.before[1] === 1 && x.before[2] === true && x.dispatched === 1,
    ),
  )
  assert.deepEqual(
    results.map((x) => x.after),
    Array(6).fill([[], 0]),
  )
  // CHECK late-sync-cancel-active
  assert.deepEqual(
    results.map((x) => x.result),
    [
      '完成',
      '主动退出',
      '网络连接异常。',
      '完成',
      '网络连接异常，请核对操作结果。',
      '响应无效，请刷新核对。',
    ],
  )
})

test('共用操作提交使用浏览器生成的 UUID 或紧凑编号，先登记后提交且每次只分配一次', async (t) => {
  const p = await component(t)
  const result = await p.evaluate(async () => {
    const api = await import('/src/api.ts')
    const { submitOperation } = await import('/src/adapters/apiV2.ts')
    api.bindSessionDevice('sample')
    api.bindMutationReadiness(() => true)
    const log = []
    window.fetch = async (_, options) => {
      const body = JSON.parse(options.body)
      log.push(['send', body.operationId, body.connectionEpoch])
      return new Response('{}')
    }
    const submit = () =>
      submitOperation(
        '/api/v2/targets/east/threads/a/settings',
        { target: 'east', epoch: 'e' },
        { model: 'example' },
        (id) => log.push(['journal', id]),
        'PATCH',
      )
    await submit()
    Object.defineProperty(crypto, 'randomUUID', { value: undefined, configurable: true })
    await submit()
    await submit()
    return log
  })
  // CHECK late-sync-id
  assert.match(result[0][1], /^[a-f0-9]{8}(-[a-f0-9]{4}){3}-[a-f0-9]{12}$/)
  // CHECK late-sync-compact-id
  for (const i of [2, 4]) assert.match(result[i][1], /^[a-f0-9]{32}$/)
  assert.notEqual(result[2][1], result[4][1])
  // CHECK late-sync-before-dispatch
  assert.equal(result.length, 6)
  for (const i of [0, 2, 4]) {
    assert.equal(result[i][0], 'journal')
    assert.deepEqual(result[i + 1], ['send', result[i][1], 'e'])
  }
})

test('会话摘要验证共同拦截损坏的设备目录、活跃清单和控制快照', async (t) => {
  const p = await component(t)
  const results = await p.evaluate(async () => {
    const api = await import('/src/api.ts')
    const { ApiV2Adapter } = await import('/src/adapters/apiV2.ts')
    const { normalizeThread } = await import('/src/types.ts')
    api.bindSessionDevice('sample')
    const adapter = new ApiV2Adapter()
    const scope = { target: 'east', epoch: 'e', threadId: 'a' }
    const base = {
      id: 'a',
      title: '演示',
      cwd: '/fixture',
      flags: [],
      pendingCount: 0,
      needsAttention: false,
      canSend: true,
    }
    const overrides = [
      { id: 1 },
      { title: null },
      { cwd: 0 },
      { flags: false },
      { pendingCount: 0.1 },
      { pendingKeys: null },
      { pendingKeys: ['a', null] },
      { needsAttention: 'yes' },
      { planReleasePending: 'yes' },
      { canSend: 1 },
    ]
    const checks = overrides.map((extra) => {
      try {
        normalizeThread({ ...base, ...extra })
        return false
      } catch (e) {
        return e.message
      }
    })
    const response = async (path) => {
      const request = new URL(path, location.href)
      const bad = { ...base, pendingKeys: [1] }
      const data = {
        targetId: scope.target,
        epoch: scope.epoch,
        threads: [bad],
        loadedIds: ['a'],
        loadedComplete: true,
        nextCursor: null,
      }
      if (request.pathname.endsWith('/control')) return { thread: bad, ...data }
      if (request.pathname.endsWith('/operations')) return { items: [] }
      if (request.pathname.endsWith('/targets'))
        return { items: [{ id: 'east', manageable: true, connectionState: 'online' }] }
      return data
    }
    window.fetch = async (path) => new Response(JSON.stringify(await response(path)))
    const signal = new AbortController().signal
    const probes = await Promise.all(
      [
        adapter.readActiveCatalog('east', signal),
        adapter.readCatalogPage(scope, { archived: false, search: '' }, null, signal),
        adapter.readCommandControl(scope, signal),
      ].map((v) => v.then(() => false).catch((e) => e.message)),
    )
    const compatible = normalizeThread(base)
    const roles = ['user', 'agent', 'tool', null].map(
      (role) => normalizeThread({ ...base, lastMessage: { role, preview: '示例' } }).lastMessage,
    )
    return {
      checks,
      probes,
      roles,
      compatible: [compatible.model, compatible.status, compatible.activeTurnId, compatible.lastMessage],
    }
  })
  // CHECK late-sync-bad-summary
  assert.deepEqual(results.checks, Array(10).fill('会话数据格式不兼容。'))
  // CHECK late-sync-bad-stream
  assert.deepEqual(results.probes, Array(3).fill('会话数据格式不兼容。'))
  // CHECK late-sync-optional-summary
  assert.deepEqual(results.compatible, [null, 'unknown', null, null])
  // CHECK late-sync-preview-role
  assert.deepEqual(results.roles, [
    { role: 'user', preview: '示例' },
    { role: 'agent', preview: '示例' },
    null,
    null,
  ])
})

test('刷新工作台待办索引遇到 401 后复核登录并清理原工作台', () =>
  workbench(async ({ page: p, controls, api, commandWrites, lifecycleWrites }) => {
    const path = api + '/targets/east/pending'
    controls.expireOnRead = path
    const failed = p.waitForResponse((r) => new URL(r.url()).pathname === path && r.status() === 401)
    await button(p, '扫描会话').click()
    await failed
    await p.getByRole('heading', { name: '登录工作台' }).waitFor()
    await gone(p.locator('.workspace'))
    // CHECK late-sync-index-expired
    assert.deepEqual(
      [controls.expireOnRead, await p.locator('.thread-row').count(), commandWrites, lifecycleWrites],
      ['', 0, [], []],
    )
  }))

test('刷新设备清单遇到普通错误保留上次目录，用户重新扫描成功后清掉全局错误', () =>
  workbench(async ({ page: p, sessionRow, commandWrites, lifecycleWrites }) => {
    await sessionRow('项目 A').waitFor()
    await p.route(
      '**/api/v2/targets',
      (route) => route.fulfill({ status: 409, json: { detail: '读取状态已变化' } }),
      { times: 1 },
    )
    const error = p.getByRole('alert').filter({ hasText: '读取状态已变化' })
    await button(p, '扫描会话').click()
    await error.waitFor()
    // CHECK late-sync-list-failure
    assert.ok(await sessionRow('项目 A').isVisible())
    await button(p, '扫描会话').click()
    await gone(error)
    // CHECK late-sync-list-retry
    assert.ok(await sessionRow('项目 A').isVisible())
    assert.deepEqual([commandWrites, lifecycleWrites], [[], []])
  }))
