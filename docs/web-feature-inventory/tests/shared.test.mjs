import { readFileSync } from 'node:fs'
import { join } from 'node:path'
import { compileFunction } from 'node:vm'
import { test, assert, load, root, active, button, component } from './harness.mjs'
import { workbench, gone, phone } from './workbench.mjs'

for (const endpoint of ['targets', 'targets/east/active-threads', 'targets/east/threads']) {
  test('目录自动更新期间收到 401 后复核身份，清除目录和工作台 ' + endpoint, () =>
    workbench(async ({ page: p, controls, api, writes, commandWrites, lifecycleWrites }) => {
      controls.expireOnRead = api + '/' + endpoint
      const offset = writes.length
      const denied = p.waitForResponse(
        (r) => new URL(r.url()).pathname === api + '/' + endpoint && r.status() === 401,
      )
      await button(p, '扫描会话').click()
      await denied
      await p.getByRole('heading', { name: '登录工作台' }).waitFor()
      await gone(p.locator('.workspace'))
      // CHECK shared-expired
      assert.deepEqual(
        [
          controls.expireOnRead,
          await p.locator('.thread-row').count(),
          commandWrites,
          lifecycleWrites,
          writes.slice(offset),
        ],
        ['', 0, [], [], []],
      )
    }),
  )
}
test('卸载搜索范围会取消尚未提交的 300 毫秒搜索词', async (t) => {
  const p = await component(t)
  await p.clock.install()
  await p.clock.pauseAt(new Date(Date.now() + 2000))
  await p.evaluate(async () => {
    const { useSessionList } = await import('/src/workspace/sessionListStore.ts')
    const { effectScope, ref, nextTick } = window.Vue
    window.scope = effectScope()
    window.list = scope.run(() =>
      useSessionList({
        appearance: ref({ sessionSort: 'manual' }),
        canNotify: () => true,
        refs: ref([]),
        environments: ref([]),
        initialArchived: false,
        inputTime: () => 0,
        preference: () => ({}),
        timeSource: { updating: () => false, identityKey: () => '' },
        searchSource: {},
      }),
    )
    list.search.value = '  甲  '
    await nextTick()
  })
  await p.clock.runFor(300)
  assert.equal(await p.evaluate(() => list.query.value), '甲')
  await p.evaluate(async () => {
    list.search.value = '乙'
    await Vue.nextTick()
    scope.stop()
  })
  await p.clock.runFor(301)
  // CHECK shared-dispose
  assert.equal(await p.evaluate(() => list.query.value), '甲')
})

for (const mode of ['desktop', 'drawer', 'reader']) {
  test('关闭资料后按当前宽度与会话视图恢复焦点 ' + mode, () =>
    workbench(
      async ({ page: p, open }) => {
        const rail = button(p, '展开导航侧栏')
        const avatar = button(p, /用户账户菜单$/)
        if (mode === 'reader') await open()
        if (mode === 'drawer') await rail.tap()
        await avatar.click()
        await p.getByRole('menuitem', { name: '用户资料' }).click()
        const close = button(p, '关闭用户资料')
        await close.waitFor()
        if (mode === 'reader') await p.setViewportSize({ width: 390, height: 820 })
        await close.click()
        // CHECK shared-profile
        await active(mode === 'desktop' ? avatar : mode === 'drawer' ? rail : button(p, '返回会话列表'))
      },
      mode === 'drawer' ? phone : {},
    ),
  )
}

// Exercise the actual watcher with Vue's scheduler. Only the dependencies named by
// the watcher are supplied, so no private workbench connection is needed.
test('控制未附加时按原生范围和目录变化复核一次，隐藏、探测、代次不符时停止', async () => {
  const vue = load('vue'),
    { ref, watch, nextTick } = vue
  const source = readFileSync(join(root, 'src/workspace/SessionWorkspace.vue'), 'utf8')
  const part = source.split('\n').slice(1234, 1246).join('\n')
  assert.match(part, /^watch\(/)
  const register = compileFunction('return ' + part, [
    'current',
    'versions',
    'sessionSyncing',
    'probing',
    'rowKey',
    'watch',
    'document',
    'commands',
  ])
  const row = ref({ threadId: 'a', epoch: 'g', target: 't', thread: { attached: false } })
  const versions = ref({ t: { epoch: 'g', catalogRevision: 1 } })
  const waiting = ref(true),
    probing = ref(false),
    doc = { visibilityState: 'visible' }
  const calls = []
  const stop = register(row, versions, waiting, probing, (it) => it.threadId, watch, doc, {
    refresh(force) {
      calls.push([force, row.value.threadId, versions.value.t.catalogRevision, row.value.thread.attached])
    },
  })
  const change = async (fn) => {
    fn()
    await nextTick()
  }
  try {
    await change(() => {
      versions.value.t.catalogRevision = 2
    })
    await change(() => {
      versions.value = { t: { ...versions.value.t } }
    })
    // CHECK shared-revision
    assert.deepEqual(calls, [[true, 'a', 2, false]])
    await change(() => {
      row.value.thread.attached = true
    })
    // CHECK shared-attached
    assert.deepEqual(calls.at(-1), [true, 'a', 2, true])
    await change(() => {
      row.value.threadId = 'b'
    })
    // CHECK shared-row
    assert.deepEqual(calls.at(-1), [true, 'b', 2, true])
    doc.visibilityState = 'hidden'
    await change(() => {
      versions.value.t.catalogRevision++
    })
    doc.visibilityState = 'visible'
    probing.value = true
    await change(() => {
      versions.value.t.catalogRevision++
    })
    probing.value = false
    await change(() => {
      versions.value.t.epoch = 'next'
    })
    await change(() => {
      waiting.value = false
      row.value.epoch = 'next'
    })
    // CHECK shared-quiet
    assert.equal(calls.length, 3)
  } finally {
    stop()
  }
})
