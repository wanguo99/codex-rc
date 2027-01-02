import { test, assert, component, mount, emitted, button, field, patch } from './harness.mjs'
import { gone, tick } from './workbench.mjs'

// Keep the product's own AbortSignal.any(), fetch wrapper, identity coordinator
// and Vue observers. Fire the chosen deadline without waiting for wall time.
async function setup(t, block = '') {
  const p = await component(t)
  await p.evaluate(async (blocked) => {
    const api = await import('/src/api.ts')
    const { createSessionCoordinator } = await import('/src/auth/sessionCoordinator.ts')
    const coordinator = createSessionCoordinator(
      {
        identity: async () => ({
          authenticated: true,
          mustChangePassword: false,
          identity: { principalId: 'case', workspaceId: 'space', deviceId: 'fixture-device' },
        }),
      },
      api.bindSessionDevice,
    )
    const { identity } = await coordinator.restore()
    api.bindMutationReadiness(() => coordinator.canWrite(identity))
    window.openManager = (panel) =>
      window.mount(
        'app/ManagementPanel.vue',
        {
          panel,
          mobile: false,
          identity,
          name: 'case',
          admin: true,
          accountTickets: true,
          accountRecovery: true,
          canOffboard: true,
          randomPassword: false,
          identityCurrent: coordinator.isCurrent,
          identityWriteReady: coordinator.canWrite,
          verifySensitive: coordinator.verifySensitive,
        },
        {},
        ['expired', 'changed'],
      )
    window.deadlines = []
    window.received = []
    window.closedReads = []
    window.blocked = blocked
    window.rejectOnce = null
    window.machines = [
      {
        id: 'demo',
        label: '示例连接',
        role: 'owner',
        manageable: true,
        status: 'unconfigured',
        connectionState: 'offline',
        configRevision: 1,
        kind: 'ssh',
      },
    ]
    const clocks = []
    AbortSignal.timeout = (ms) => {
      const clock = new AbortController()
      deadlines.push(ms)
      clocks.push(clock)
      return clock.signal
    }
    window.expire = () => clocks.at(-1).abort(new DOMException('fixture deadline', 'TimeoutError'))
    const fetchSource = window.fetch
    window.fetch = async (path, options) => {
      if (typeof path !== 'string' || !path.startsWith('/api/v2/')) return fetchSource(path, options)
      const key = options.method + ' ' + path.slice(8)
      received.push(key)
      if (key === window.blocked) {
        return new Promise((_, reject) => {
          const signal = options.signal
          signal.addEventListener(
            'abort',
            () => {
              closedReads.push(key)
              reject(signal.reason)
            },
            { once: true },
          )
        })
      }
      if (key === window.rejectOnce?.key) {
        const { status } = window.rejectOnce
        window.rejectOnce = null
        return Response.json({ detail: 'fixture refusal' }, { status })
      }
      if (key === 'GET admin/users')
        return Response.json({
          items: [
            {
              id: 'example',
              username: 'example',
              platformRole: 'user',
              enabled: true,
              mustChangePassword: false,
            },
          ],
        })
      if (key === 'GET targets') return Response.json({ items: machines })
      if (key === 'GET targets/demo/status')
        return Response.json({
          targetId: 'demo',
          state: 'offline',
          binding: { address: '192.0.2.42', port: 22, linuxUser: 'demo' },
        })
      if (key === 'GET targets/demo/credentials') return Response.json({ active: null, candidate: null })
      if (key === 'GET auth/recovery-settings') return Response.json({ method: 'code' })
      return Response.json({ items: [], selfService: true, directOnly: true })
    }
  }, block)
  return p
}

test('用户列表和两次凭据读取共享同一个十五秒期限，末次超时不发布半份记录', async (t) => {
  const block = 'GET admin/open-invitations'
  const p = await setup(t, block)
  await p.evaluate(() => openManager('users'))
  await p.waitForFunction((key) => received.includes(key), block)
  await p.getByText('正在读取…', { exact: true }).waitFor()
  // CHECK auto-users-budget
  assert.deepEqual(await p.evaluate(() => [deadlines, received]), [
    [15000],
    ['GET admin/users', 'GET admin/account-tickets', block],
  ])
  await p.evaluate(() => expire())
  await p.getByText('暂无用户。').waitFor()
  // CHECK auto-users-deadline
  assert.deepEqual(await p.evaluate(() => [closedReads, calls]), [[block], []])
  assert.equal(await field(p, 'example 的操作').count(), 0)
  assert.equal(await p.getByRole('alert').count(), 0)
})

test('连接列表显式刷新超时只撤下等待提示，保留最后一次可见的记录', async (t) => {
  const p = await setup(t)
  await p.evaluate(() => openManager('targets'))
  const row = p.locator('[data-environment-id="demo"]')
  const reload = button(p, '刷新连接列表')
  await row.waitFor()
  await p.evaluate(() => {
    window.blocked = 'GET targets'
  })
  await reload.click()
  await p.getByText('正在读取…', { exact: true }).waitFor()
  assert.ok(await reload.isDisabled())
  assert.deepEqual(await p.evaluate(() => deadlines), [15000, 15000])
  await p.evaluate(() => expire())
  await gone(p.getByText('正在读取…', { exact: true }))
  // CHECK auto-targets-deadline
  assert.ok(await row.isVisible())
  assert.ok(await reload.isEnabled())
  assert.deepEqual(
    await p.evaluate(() => [closedReads, received.filter((k) => k === 'GET targets').length]),
    [['GET targets'], 2],
  )
  assert.equal(await p.getByRole('alert').count(), 0)
  await p.evaluate(() => {
    window.blocked = ''
    machines.length = 0
  })
  await reload.click()
  // CHECK auto-targets-recover
  await p.getByText('还没有 SSH 连接').waitFor()
  assert.equal(await row.count(), 0)
})

test('管理列表切换时中止旧读取，卸载后不接收在途响应', async (t) => {
  const p = await setup(t, 'GET admin/account-tickets')
  await p.evaluate(() => openManager('users'))
  await p.waitForFunction(() => received.includes('GET admin/account-tickets'))
  await patch(p, { panel: 'targets' })
  await p.locator('[data-environment-id="demo"]').waitFor()
  // CHECK auto-users-retire
  assert.deepEqual(await p.evaluate(() => closedReads), ['GET admin/account-tickets'])
  assert.ok(!(await p.evaluate(() => received.includes('GET admin/open-invitations'))))
  assert.equal(await p.getByRole('alert').count(), 0)
  await p.evaluate(() => {
    window.blocked = 'GET targets'
  })
  await button(p, '刷新连接列表').click()
  await p.getByText('正在读取…', { exact: true }).waitFor()
  await p.evaluate(() => mountedApp.unmount())
  await tick(p)
  // CHECK auto-targets-retire
  assert.deepEqual(await p.evaluate(() => closedReads), ['GET admin/account-tickets', 'GET targets'])
  assert.deepEqual(await emitted(p), [])
})

test('目标列表拒绝时清空连接，普通错误保留，策略刷新失败后保留已就绪状态', async (t) => {
  const p = await setup(t)
  await p.evaluate(() => openManager('targets'))
  const row = p.locator('[data-environment-id="demo"]')
  const reload = button(p, '刷新连接列表')
  const add = p.locator('.enrollment-toggle')
  const alert = p.getByRole('alert').filter({ hasText: 'fixture refusal' })
  await row.waitFor()
  const fail = async (key, status) => {
    await p.evaluate(
      ([key, status]) => {
        window.rejectOnce = { key, status }
      },
      [key, status],
    )
    await reload.click()
    await alert.waitFor()
    await tick(p)
  }
  await fail('GET enrollment-policy', 403)
  // CHECK auto-policy-still-ready
  assert.ok(await add.isEnabled())
  assert.ok(await row.isVisible())
  await reload.click()
  await gone(alert)
  await fail('GET targets', 400)
  // CHECK auto-targets-ordinary-error
  assert.ok(await row.isVisible())
  for (const status of [403, 404]) {
    await reload.click()
    await gone(alert)
    await row.waitFor()
    await fail('GET targets', status)
    // CHECK auto-targets-forbidden
    assert.equal(await row.count(), 0)
    assert.ok(await p.getByText('还没有 SSH 连接').isVisible())
    assert.deepEqual(await emitted(p), [])
  }
})

for (const path of ['status', 'credentials']) {
  test('连接详情单独读取 ' + path + ' 收到 404 时通知工作台并刷新设备', async (t) => {
    const p = await setup(t)
    await p.evaluate(() => openManager('targets'))
    const row = p.locator('[data-environment-id="demo"]')
    await row.waitFor()
    await p.evaluate((path) => {
      window.rejectOnce = { key: 'GET targets/demo/' + path, status: 404 }
    }, path)
    await button(row, '详情').click()
    await p.waitForFunction(() => calls.some(([key]) => key === 'changed'))
    // CHECK auto-detail-missing
    assert.equal(await p.evaluate(() => received.filter((k) => k === 'GET targets').length), 2)
    assert.deepEqual(await p.evaluate(() => calls.filter(([name]) => name !== 'locked')), [['changed']])
    assert.ok(await row.isVisible())
  })
}

const ticketFlows = [
  ['register', '注册', 'register'],
  ['recover', '恢复码找回', 'recover', 'code'],
  ['recover', '回答找回', 'recover', 'question'],
  ['recover', '恢复码和回答找回', 'recover', 'both'],
  ['admin-recovery', '管理员找回', 'account-tickets/consume'],
  ['invite', '定向邀请', 'account-tickets/consume'],
  ['invite', '开放邀请', 'account-tickets/consume'],
]
for (const [flow, title, endpoint, method] of ticketFlows) {
  test(title + '写入十五秒无回包，不自动重发，保留账号并清空敏感编辑框', async (t) => {
    const blocked = 'POST auth/' + endpoint
    const p = await setup(t, blocked)
    const username = title === '开放邀请' ? '' : 'sample'
    await mount(p, 'app/AccountTicketForm.vue', { seed: { flow, username, code: 'example-only' } }, [
      'accepted',
    ])
    const name = field(p, '用户名')
    if (!username) await name.fill('sample')
    if (flow === 'recover') {
      await field(p, '恢复方式').selectOption(method)
    }
    if (method === 'question' || method === 'both') {
      await field(p, '辅助问题').selectOption('personal-phrase')
      await field(p, '找回答案').fill('synthetic recovery response')
    }
    const pass = field(p, '新密码')
    const again = field(p, '确认新密码')
    const submit = button(p, flow === 'register' ? '创建账号' : '设置密码')
    await pass.fill('synthetic example value')
    await again.fill('synthetic example value')
    await submit.click()
    await p.waitForFunction(() => received.length === 1)
    assert.ok(await submit.isDisabled())
    assert.ok(await button(p, '返回登录').isDisabled())
    assert.deepEqual(await p.evaluate(() => deadlines), [15000])
    await p.evaluate(() => expire())
    await p.getByRole('alert').waitFor()
    // CHECK auto-ticket-deadline
    assert.match(await p.getByRole('alert').innerText(), /核对操作结果/)
    assert.deepEqual(await p.evaluate(() => [received, closedReads, calls]), [[blocked], [blocked], []])
    assert.ok(await submit.isEnabled())
    assert.equal(await name.inputValue(), 'sample')
    assert.deepEqual([await pass.inputValue(), await again.inputValue()], ['', ''])
    if (flow !== 'register' && method !== 'question') {
      const code = flow === 'invite' ? '一次性凭据' : flow === 'recover' ? '恢复码' : '管理员恢复码'
      // CHECK auto-ticket-code-kept
      assert.equal(await field(p, code).inputValue(), 'example-only')
    }
    if (method === 'question' || method === 'both') {
      // CHECK auto-ticket-answer-cleared
      assert.equal(await field(p, '找回答案').inputValue(), '')
    }
  })
}

test('邀请表单被替换时主动中止在途设置，旧结果不进入新表单', async (t) => {
  const blocked = 'POST auth/account-tickets/consume'
  const p = await setup(t, blocked)
  const invite = (username) =>
    mount(
      p,
      'app/AccountTicketForm.vue',
      {
        seed: { flow: 'invite', username, code: 'synthetic-only' },
      },
      ['accepted'],
    )
  await invite('alpha')
  await field(p, '新密码').fill('synthetic example value')
  await field(p, '确认新密码').fill('synthetic example value')
  await button(p, '设置密码').click()
  await p.waitForFunction(() => received.length === 1)
  await invite('bravo')
  await tick(p)
  // CHECK auto-ticket-unmount
  assert.deepEqual(await p.evaluate(() => [received, closedReads, calls]), [[blocked], [blocked], []])
  assert.equal(await field(p, '用户名').inputValue(), 'bravo')
  assert.equal(await p.getByRole('alert').count(), 0)
  assert.ok(await button(p, '设置密码').isEnabled())
})

test('找回设置首次读取二十秒到期，保存另计二十秒并清掉回答', async (t) => {
  const get = 'GET auth/recovery-settings'
  const post = 'POST auth/recovery-settings'
  const p = await setup(t, get)
  await mount(p, 'app/RecoverySettings.vue', { admin: false })
  const save = button(p, '保存找回设置')
  const mode = field(p, '找回方式')
  const alert = p.getByRole('alert')
  await p.waitForFunction(() => received.length === 1)
  assert.ok(await mode.isDisabled())
  assert.ok(await save.isDisabled())
  await p.evaluate(() => expire())
  await alert.waitFor()
  // CHECK auto-recovery-read-deadline
  assert.match(await alert.innerText(), /fixture deadline/)
  assert.deepEqual(await p.evaluate(() => [deadlines, closedReads]), [[20000], [get]])
  assert.equal(await mode.inputValue(), 'code')
  assert.ok(await mode.isEnabled())
  await mode.selectOption('both')
  await field(p, '辅助问题').selectOption('personal-phrase')
  const answer = field(p, '找回答案')
  await answer.fill('synthetic recovery response')
  await p.evaluate((path) => {
    window.blocked = path
  }, post)
  await save.click()
  await p.waitForFunction(() => received.length === 2)
  assert.ok(await save.isDisabled())
  await p.evaluate(() => expire())
  await alert.waitFor()
  // CHECK auto-recovery-write-deadline
  assert.match(await alert.innerText(), /核对操作结果/)
  assert.deepEqual(await p.evaluate(() => [deadlines, received, closedReads]), [
    [20000, 20000],
    [get, post],
    [get, post],
  ])
  assert.equal(await answer.inputValue(), '')
  assert.equal(await mode.inputValue(), 'both')
  assert.equal(await field(p, '辅助问题').inputValue(), 'personal-phrase')
  assert.ok(await save.isEnabled())
  assert.equal(await p.getByRole('status').count(), 0)
})
