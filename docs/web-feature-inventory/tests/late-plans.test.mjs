import { test, assert, component, button, field } from './harness.mjs'
import { workbench, tick } from './workbench.mjs'

const prepare = async ({ page: p, a, versions }) => {
  const scope = { targetId: 'east', epoch: versions.east.epoch }
  await p.route('**/targets/east/threads/shared/details*', (route) =>
    route.fulfill({
      json: {
        ...scope,
        thread: a,
        threadId: a.id,
        goal: { goal: null },
        children: { items: [] },
      },
    }),
  )
  await p.route('**/targets/east/plan-tool*', (route) =>
    route.fulfill({
      json: {
        ...scope,
        enabled: true,
        effective: true,
        writable: true,
        reason: null,
        revision: 'e'.repeat(64),
      },
    }),
  )
}

test('工作计划、任务目标和子智能体共用延迟载入的分包，应用原会话只在明确配置后取分包', () =>
  workbench(
    async ({ page: p, open }) => {
      await open()
      const assets = []
      p.on('request', (request) => {
        const m = new URL(request.url()).pathname.match(/\/(TaskProgress|PlanRelease)-[^/]+\.js$/)
        if (m) assets.push(m[1])
      })
      const counts = () =>
        p.evaluate(
          () =>
            performance
              .getEntriesByType('resource')
              .filter((x) => /\/(TaskProgress|PlanRelease)-[^/]+\.js$/.test(x.name)).length,
        )
      assert.equal(await counts(), 0)
      const more = button(p, '当前会话更多操作')
      await more.click()
      await button(p, '子智能体').waitFor()
      // CHECK late-plans-load-menu
      assert.equal(await counts(), 0)
      await button(p, '子智能体').click()
      await button(p, '关闭子智能体').click()
      assert.deepEqual(assets, ['TaskProgress'])
      await more.click()
      await button(p, '任务目标').click()
      await button(p, '关闭任务目标').click()
      await button(p.locator('.chat-header'), '工作计划').click()
      await p.locator('.plan-tool summary').waitFor()
      // CHECK late-plans-load-reuse
      assert.deepEqual(assets, ['TaskProgress'])
      await p.locator('.plan-tool summary').click()
      await button(p, '应用到原会话').waitFor()
      // CHECK late-plans-load-release
      assert.deepEqual(assets, ['TaskProgress', 'PlanRelease'])
    },
    {},
    prepare,
  ))

test('工作计划分包不可用时未挂载任务分区，聊天输入保持原值且没有读取分区', () =>
  workbench(
    async ({ page: p, open, input }) => {
      await open()
      await input.fill('示例输入')
      const reads = []
      p.on('request', (r) => {
        if (r.url().includes('/threads/shared/details')) reads.push(r.url())
      })
      await p.route('**/assets/TaskProgress-*.js', (r) => r.abort('failed'))
      const fail = p.waitForEvent('requestfailed', {
        predicate: (r) => r.url().includes('/assets/TaskProgress-'),
      })
      await button(p.locator('.chat-header'), '工作计划').click()
      await fail
      await tick(p)
      // CHECK late-plans-load-failure
      assert.equal(await button(p, '关闭工作计划').count(), 0)
      assert.deepEqual(reads, [])
      assert.equal(await input.inputValue(), '示例输入')
      assert.equal(await p.evaluate(() => sessionStorage.getItem('codex-rc.startup-retry')), null)
    },
    {},
    prepare,
  ))

test('应用原会话分包不可用时仍可查看计划配置，没有触发应用和变更操作', () =>
  workbench(
    async ({ page: p, open }) => {
      await open()
      const operations = []
      p.on('request', (r) => {
        if (r.url().includes('/plan-release') || (r.url().includes('/plan-tool') && r.method() !== 'GET'))
          operations.push(r.method())
      })
      await p.route('**/assets/PlanRelease-*.js', (r) => r.abort('failed'))
      const fail = p.waitForEvent('requestfailed', {
        predicate: (r) => r.url().includes('/assets/PlanRelease-'),
      })
      await button(p.locator('.chat-header'), '工作计划').click()
      await p.locator('.plan-tool summary').click()
      await fail
      await tick(p)
      // CHECK late-plans-load-release-failure
      assert.equal(await button(p, '应用到原会话').count(), 0)
      assert.ok(await button(p, '关闭计划工具').isVisible())
      assert.deepEqual(operations, [])
    },
    {},
    prepare,
  ))

async function preview(p) {
  await p.evaluate(async () => {
    const { ApiError } = await import('/src/api.ts')
    const revision = 'e'.repeat(64)
    window.sample = { goal: null, fail: null, reads: [] }
    await window.mount('workspace/TaskProgress.vue', {
      section: 'plan',
      thread: {
        title: '演示',
        id: 'a',
        attached: true,
        status: 'idle',
        flags: [],
        goalRevision: 1,
        collaborationMode: 'default',
        modeRevision: 'd'.repeat(32),
        proposalRevision: revision,
      },
      scope: { target: 'east', epoch: 'current', threadId: 'a' },
      current: () => true,
      writable: () => true,
      mode: { enabled: true, changing: false },
      'onUpdate:section': (value) => {
        props.section = value
      },
      adapter: {
        async readSessionDetails(_, signal, section) {
          sample.reads.push(section)
          const fail = sample.fail
          if (fail) {
            if (fail === 'invalid') throw new Error('测试异常')
            throw new ApiError('测试异常', fail === 'temporary' ? 0 : fail, undefined, fail === 'temporary')
          }
          return {
            proposal: { revision, text: '初始方案', truncated: false },
            goal: sample.goal,
            creationModes: true,
            hasGoals: true,
          }
        },
      },
    })
  })
  await button(p, '设置任务目标').click()
  const input = field(p, '目标内容')
  await input.fill('预览中的修改')
  return input
}
const update = (p, change) =>
  p.evaluate((change) => {
    Object.assign(sample, change)
  }, change)
const refresh = async (p, fail) => {
  await update(p, { fail })
  await button(p, '刷新').click()
  if (fail) await p.getByRole('alert').filter({ hasText: '测试异常' }).waitFor()
}
const assigned = { status: 'paused', objective: '实际目标', updatedAt: 3 }
test('方案预览刷新遇临时故障时隐藏内容，重读成功后恢复用户填写的目标', async (t) => {
  const p = await component(t)
  const input = await preview(p)
  for (const reason of [429, 503, 'temporary']) {
    await refresh(p, reason)
    // CHECK late-plans-temp
    assert.equal(await input.count(), 0)
    assert.equal(await button(p, '创建并开始').count(), 0)
    await refresh(p, null)
    assert.equal(await input.inputValue(), '预览中的修改')
  }
})

test('访问被拒、范围不符、内容损坏或失去接入均清空方案预览，不显示上次信息', async (t) => {
  const p = await component(t)
  for (const reason of [403, 409, 'invalid', 'detached']) {
    const input = await preview(p)
    if (reason === 'detached') {
      await p.evaluate(() => (props.thread.attached = false))
      await p.getByText('请先接入会话。').waitFor()
      await p.evaluate(() => (props.thread.attached = true))
    } else {
      await refresh(p, reason)
      await refresh(p, null)
    }
    await button(p, '创建目标').waitFor()
    // CHECK late-plans-discard
    assert.equal(await input.count(), 0)
    assert.equal(await button(p, '返回工作计划').count(), 0)
    await button(p, '创建目标').click()
    assert.equal(await input.inputValue(), '')
  }
})

test('已转为只读的冲突草稿只在临时刷新失败后保留，失去接入或权限时清除', async (t) => {
  const p = await component(t)
  for (const reason of [403, 'detached']) {
    await preview(p)
    await update(p, { goal: assigned })
    await refresh(p, null)
    const summary = p.getByText('之前编辑的目标草稿')
    await summary.waitFor()
    await refresh(p, 503)
    await refresh(p, null)
    await summary.click()
    // CHECK late-plans-saved-temp
    await p.getByText('预览中的修改', { exact: true }).waitFor()
    if (reason === 'detached') {
      await p.evaluate(() => (props.thread.attached = false))
      await p.getByText('请先接入会话。').waitFor()
      await p.evaluate(() => (props.thread.attached = true))
    } else {
      await refresh(p, reason)
      await refresh(p, null)
    }
    await p.getByText('实际目标', { exact: true }).waitFor()
    // CHECK late-plans-saved-discard
    assert.equal(await summary.count(), 0)
  }
})

test('没有改过的方案遇到已存在目标时仅展示当前实际目标', async (t) => {
  const p = await component(t)
  const input = await preview(p)
  await input.fill('初始方案')
  await update(p, { goal: assigned })
  await refresh(p, null)
  await p.getByText('实际目标', { exact: true }).waitFor()
  // CHECK late-plans-same
  assert.equal(await p.getByText('之前编辑的目标草稿').count(), 0)
  assert.equal(await input.count(), 0)
})
