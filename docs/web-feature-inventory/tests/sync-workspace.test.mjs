import { assert, component, test, mount, patch } from './harness.mjs'
import { workbench, tick } from './workbench.mjs'

test('首次目录覆盖事件，整表替换清理旧代次，待处理与通知修订单独处理', async (t) => {
  const p = await component(t)
  const result = await p.evaluate(async () => {
    const { createWorkspaceEventHandler } = await import('/src/workspace/workspaceSync.ts')
    let valid = false,
      initial = true
    const calls = []
    const event =
      (name) =>
      (...values) =>
        calls.push([name, ...values])
    const versions = { value: null }
    const selected = { value: { target: 'a', epoch: 'one', threadId: 't' } }
    const catalog = {
      value: [
        { kind: 'ready', page: selected.value },
        { kind: 'ready', page: { target: 'b', epoch: 'old' } },
        { kind: 'error' },
      ],
    }
    const handler = createWorkspaceEventHandler({
      versions,
      selected,
      catalog,
      identityCurrent: () => valid,
      initialReadInFlight: () => initial,
      ...Object.fromEntries(
        [
          'connected',
          'disconnected',
          'probing',
          'responsive',
          'refreshMutes',
          'resetSelection',
          'applyPendingVersions',
          'refreshPending',
          'schedule',
          'receiveTranscript',
          'pruneEnvironmentData',
        ].map((k) => [k, event(k)]),
      ),
    })
    const publish = (revision, epoch = 'one') =>
      handler({ kind: 'versions', versions: { a: { epoch, revision } } })
    publish(1)
    handler({ kind: 'mutes', revision: 77 })
    const ignored = calls.length
    valid = true
    publish(1)
    const first = [calls.splice(0).map((x) => x[0]), catalog.value.map((i) => i.kind)]
    initial = false
    publish(2)
    const advanced = calls.splice(0)
    publish(1, 'two')
    const changed = [
      calls.splice(0).map(([n, v]) => [n, n === 'schedule' ? v : null]),
      catalog.value.map((i) => i.kind),
      versions.value,
    ]
    handler({ kind: 'versions', versions: {} })
    const gone = calls.splice(0).at(-1)
    handler({ kind: 'mutes', revision: 9 })
    handler({ kind: 'probing' })
    handler({ kind: 'responsive' })
    handler({ kind: 'transcript', reset: true })
    handler({ kind: 'disconnected', issue: 'restart' })
    return { ignored, first, advanced, changed, gone, events: calls, cleared: versions.value }
  })
  // CHECK sync-identity
  assert.equal(result.ignored, 0)
  // CHECK sync-initial
  assert.deepEqual(result.first, [
    ['connected', 'applyPendingVersions', 'pruneEnvironmentData'],
    ['ready', 'error'],
  ])
  // CHECK sync-advanced
  assert.deepEqual(result.advanced.slice(-2), [
    ['refreshPending', { target: 'a', epoch: 'one' }],
    ['schedule', false],
  ])
  // CHECK sync-epoch
  assert.deepEqual(result.changed, [
    [
      ['resetSelection', null],
      ['applyPendingVersions', null],
      ['pruneEnvironmentData', null],
      ['schedule', true],
    ],
    ['error'],
    { a: { epoch: 'two', revision: 1 } },
  ])
  // CHECK sync-count
  assert.deepEqual(result.gone, ['schedule', true])
  // CHECK sync-routes
  assert.deepEqual(result.events, [
    ['refreshMutes', 9],
    ['probing'],
    ['responsive'],
    ['receiveTranscript', { kind: 'transcript', reset: true }],
    ['disconnected', 'restart'],
    ['schedule', true],
  ])
  assert.equal(result.cleared, null)
})

test('服务横幅去抖，升级与重启有独立状态，超时降级，恢复提示短时可见', async (t) => {
  const p = await component(t)
  await p.clock.install()
  await p.clock.pauseAt(new Date(Date.now() + 3000))
  await mount(p, 'app/ServiceNotice.vue', { issue: null })
  const notice = p.locator('.service-notice')
  const issue = async (issue) => patch(p, { issue })
  const state = () => notice.evaluateAll((els) => els[0]?.dataset.state ?? null)
  await issue('network')
  await p.clock.runFor(699)
  // CHECK sync-notice-delay
  assert.equal(await state(), null)
  await p.clock.runFor(1)
  assert.equal(await state(), 'network')
  await issue(null)
  assert.equal(await state(), null)
  await issue('restart')
  // CHECK sync-notice-restart
  assert.equal(await notice.textContent(), '服务重启中，正在自动重连…')
  await issue('network')
  await p.clock.runFor(44999)
  // CHECK sync-notice-hold
  assert.equal(await state(), 'restart')
  await p.clock.runFor(1)
  assert.equal(await state(), 'network')
  await issue('update')
  assert.equal(await state(), 'update')
  await issue(null)
  await p.clock.runFor(2399)
  // CHECK sync-notice-restored
  assert.equal(await state(), 'restored')
  await p.clock.runFor(1)
  assert.equal(await state(), null)
})

test('选择对话、同原生号跨目标与归档视图分别更新真实页面的单选订阅', async () => {
  await workbench(
    async ({ page: p, controls, open, statusFilter, commandWrites, lifecycleWrites }) => {
      await open()
      await controls.waitForLiveSelection('east', 'shared')
      const a = controls.liveSelection
      await open('项目 B')
      await controls.waitForLiveSelection('west', 'shared')
      const b = controls.liveSelection
      // CHECK sync-desktop
      assert.ok(b.subscription > a.subscription && b.scope.epoch !== a.scope.epoch)
      await statusFilter.selectOption('archived')
      await controls.waitForLiveSelection(undefined, undefined)
      await open('归档样例')
      await tick(p)
      // CHECK sync-archived
      assert.deepEqual([controls.liveSelection.scope, commandWrites, lifecycleWrites], [null, [], []])
    },
    {},
    (ctx) => ctx.created.push({ target: 'west', thread: ctx.row('created-1', '归档样例'), archived: true }),
  )
})

test('前台十秒轮询复核控制，额度读取受 30 秒节流，缺少修订时补读偏好', async () => {
  await workbench(
    async ({ page: p, open, reads, commandWrites }) => {
      await open()
      await p.getByText('当前额度已用完，发送新消息可能仍会失败。', { exact: true }).waitFor()
      await tick(p)
      const cycle = async (advance) => {
        const before = reads.length
        const done = p.waitForResponse((res) => res.url().includes('/shared/control'))
        const pref = p.waitForResponse((res) => res.url().includes('/west/preferences'))
        const quota = advance ? p.waitForResponse((res) => res.url().includes('/east/limits')) : null
        await p.evaluate((advance) => {
          window.runPoll(advance)
        }, advance)
        await Promise.all([done, pref, quota])
        await tick(p)
        return reads.slice(before)
      }
      const first = await cycle(0)
      // CHECK sync-preferences
      assert.ok(
        first.some((v) => v.endsWith('/west/preferences')) &&
          !first.some((v) => v.endsWith('/east/preferences')),
      )
      assert.equal(
        first.some((v) => v.endsWith('/limits')),
        false,
      )
      const second = await cycle(31000)
      // CHECK sync-quota
      assert.ok(
        second.some((v) => v.endsWith('/east/limits')) && second.some((v) => v.endsWith('/shared/control')),
      )
      assert.deepEqual(commandWrites, [])
    },
    {},
    async ({ page, versions, controls }) => {
      controls.controlStatusOverride = { status: 'systemError', quotaRecovery: 'waiting' }
      versions.east.preferencesRevision = 0
      await page.addInitScript(() => {
        const interval = window.setInterval
        const original = Date.now
        const polls = []
        window.setInterval = (fn, ms, ...args) => {
          if (ms === 10000) polls.push(fn)
          return interval(fn, ms, ...args)
        }
        window.runPoll = (advance) => {
          Date.now = () => original() + advance
          for (const fn of polls) fn()
        }
      })
    },
  )
})
