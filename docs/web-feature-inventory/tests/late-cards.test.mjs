import { test, assert, component, mount, patch, emitted, button, field } from './harness.mjs'

const command = {
  key: 'decision',
  title: '命令审批',
  method: 'item/commandExecution/requestApproval',
  approvalKind: 'command',
  contextVersion: 'a'.repeat(64),
  submitted: false,
  options: ['accept', 'decline', 'cancel'],
}
const question = {
  key: 'task',
  title: '任务提问',
  method: 'agentMessage/asyncQuestion',
  questions: [{ id: 'ask', question: '测试问题', isOther: true }],
  blocking: false,
  options: [],
  responseDisabled: true,
  submitted: false,
  contextVersion: 'd'.repeat(64),
}

async function requests(p, inline, pending) {
  await p.evaluate(
    async ({ inline, pending }) => {
      const scope = { target: 'east', epoch: 'current', threadId: 'sample-id' }
      const title = '样例会话',
        environment = '测试设备',
        keys = pending.map((item) => item.key)
      const node = document.getElementById('app')
      node.className = inline ? 'reader-inline-interaction' : 'workspace'
      node.style.cssText = 'display:block;width:100vw;height:100vh'
      window.responses = []
      const props = {
        busy: false,
        responseState: () => undefined,
        respond: async (...args) => responses.push(args),
        read: async () => ({
          pending,
          permitted: true,
          messagePermitted: true,
          complete: true,
          blocked: false,
          needsAttention: true,
          drafts: new Map(pending.map((req) => [req.key, Vue.reactive({ values: {}, candidates: {} })])),
        }),
      }
      if (inline)
        await window.mount('workspace/InteractionCenter.vue', {
          ...props,
          scope,
          title,
          environment,
          revision: 1,
          pendingKeys: keys,
          hiddenKeys: [],
          complete: true,
          connected: true,
        })
      else
        await window.mount('InteractionDock.vue', {
          ...props,
          sources: [{ scope, title, environment, keys, revision: 1 }],
          automatic: () => true,
          canNotify: () => true,
          status: () => 'ready',
          previewQueued: () => () => {},
        })
    },
    { inline, pending },
  )
}

test('展开待办、题卡来源和排队条有独立提示，审批不重复显示来源', async (t) => {
  const p = await component(t)
  const subtitle = p.locator('.interaction-dock .dialog-header p')
  const origin = p.locator('.request-origin')
  const expected = '来源会话：样例会话 · 测试设备 · ID: sample-id'
  await requests(p, false, [question, command])
  await p.locator('.interaction-banner-main').click()
  await subtitle.hover()
  // CHECK late-cards-source-dock
  assert.equal(await subtitle.getAttribute('title'), '测试设备 · 样例会话')
  await origin.hover()
  // CHECK late-cards-source-question
  assert.equal(await origin.getAttribute('title'), expected)
  await p.getByPlaceholder('输入其他操作或答案').fill('待处理')
  await button(p, '排队提交').click()
  const waiting = p.locator('.interaction-deferred-answer span')
  await waiting.hover()
  // CHECK late-cards-source-queue
  assert.equal(await waiting.getAttribute('title'), '样例会话')
  await button(p, '查看详情').click()
  await subtitle.hover()
  // CHECK late-cards-source-approval
  assert.equal(await subtitle.getAttribute('title'), '测试设备 · 样例会话')
  assert.equal(await origin.count(), 1)
  assert.ok(await origin.isHidden())
  assert.equal(await p.evaluate(() => responses.length), 0)
  await requests(p, true, [question, command])
  const inline = p.locator('.request-card:not(.request-approval) .request-origin')
  await inline.hover()
  // CHECK late-cards-source-inline
  assert.equal(await inline.getAttribute('title'), expected)
  assert.ok(await p.locator('.request-approval .request-origin').isHidden())
  assert.equal(await p.evaluate(() => responses.length), 0)
})

test('缺失命令上下文时只在有有效版本时提供否定选择，缺失文件或过大时整卡只读', async (t) => {
  const p = await component(t)
  const options = ['decline', 'cancel']
  for (const [method, reason, version] of [
    [command.method, 'missing', command.contextVersion],
    [command.method, 'missing', null],
    [command.method, 'oversize', null],
    ['item/fileChange/requestApproval', 'missing', null],
    ['item/fileChange/requestApproval', 'oversize', null],
  ]) {
    const request = {
      ...command,
      method,
      options,
      contextVersion: version,
      contextIncomplete: true,
      contextIssue: reason,
    }
    if (method !== command.method) delete request.approvalKind
    await mount(p, 'PendingCard.vue', { sourceEnvironment: '测试设备', disabled: false, request }, ['answer'])
    // CHECK late-cards-missing
    assert.equal(await p.locator('.option').count(), 2)
    assert.equal(await p.locator('.option:disabled').count(), version ? 0 : 2)
    assert.equal(await p.getByText(/缺少有效的请求版本/).count(), version ? 0 : 1)
    if (version) {
      await button(p, '拒绝').click()
      await button(p, '拒绝并中断').click()
      assert.deepEqual(await emitted(p), [
        ['answer', { choice: 'decline' }],
        ['answer', { choice: 'cancel' }],
      ])
    } else assert.deepEqual(await emitted(p), [])
    await mount(p, 'InteractionPanel.vue', { title: '待办', subtitle: '设备', quickRequest: request }, [
      'quickAnswer',
    ])
    // CHECK late-cards-fast-missing
    assert.equal(await button(p, '拒绝').isEnabled(), !!version)
    assert.equal(await button(p, '同意本次').count(), 0)
  }
})

test('更新审批详情后清掉已移除的网络和权限结构，保留另一项最新格式', async (t) => {
  const p = await component(t)
  const networkContext = { host: 'example.invalid', protocol: 'https' },
    permissions = { network: { enabled: true } }
  const request = { ...command, networkContext, permissions }
  await mount(
    p,
    'PendingCard.vue',
    { sourceEnvironment: '样例环境', disabled: false, request, openDetails: true },
    ['answer'],
  )
  const net = field(p, '网络访问上下文完整内容'),
    perms = field(p, '权限申请完整内容')
  assert.equal(await net.textContent(), JSON.stringify(networkContext, null, 2))
  assert.equal(await perms.textContent(), JSON.stringify(permissions, null, 2))
  const changed = { fileSystem: { read: ['/fixture'] } }
  await patch(p, { request: { ...command, permissions: changed } })
  // CHECK late-cards-network-gone
  assert.equal(await net.count(), 0)
  assert.equal(await perms.textContent(), JSON.stringify(changed, null, 2))
  await patch(p, { request: { ...command, networkContext } })
  // CHECK late-cards-permissions-gone
  assert.equal(await perms.count(), 0)
  assert.equal(await net.textContent(), JSON.stringify(networkContext, null, 2))
  assert.deepEqual(await emitted(p), [])
})

test('只有明确的非阻塞异步题显示继续工作说明，排队和禁答提示互斥', async (t) => {
  const p = await component(t)
  await mount(p, 'PendingCard.vue', { sourceEnvironment: '样例环境', disabled: false, request: question }, [
    'answer',
  ])
  const note = p.getByText(/异步提问 · Codex 可以继续工作/)
  const disabled = p.getByText(/当前会话暂不接受答案/)
  const deferred = p.getByText(/会话有待处理审批/)
  // CHECK late-cards-async-note
  assert.equal(await note.count(), 1)
  assert.equal(await disabled.count(), 1)
  assert.equal(await deferred.count(), 0)
  await patch(p, { deferAnswer: true })
  // CHECK late-cards-priority
  assert.equal(await note.count(), 1)
  assert.equal(await disabled.count(), 0)
  assert.equal(await deferred.count(), 1)
  for (const change of [{ blocking: true }, { blocking: null }, { method: 'item/tool/requestUserInput' }]) {
    await patch(p, { deferAnswer: false, request: { ...question, ...change } })
    // CHECK late-cards-blocking
    assert.equal(await note.count(), 0)
  }
  assert.deepEqual(await emitted(p), [])
})

test('权限层级的颜色依据已声明的数据结构，非路径及非读写条目不按宽范围匹配', async (t) => {
  const p = await component(t)
  const colors = await p.evaluate(async () => {
    const { interactionTone: t } = await import('/src/interactionTone.ts')
    const fs = (entries) => ({ fileSystem: { entries } })
    return [
      [],
      {},
      null,
      { fileSystem: {} },
      { fileSystem: [] },
      fs([null]),
      fs([{ access: 'none', path: '/' }]),
      fs([{ access: 'read', path: { type: 'special', value: { kind: 'project' } } }]),
      fs([{ access: 'write', path: '  ' }]),
      fs([{ access: 'write', path: { type: 'path', path: '/etc/' } }]),
    ].map((permissions) => t({ permissions }))
  })
  // CHECK late-cards-empty-tone
  assert.deepEqual(colors.slice(0, 5), Array(5).fill('ordinary'))
  // CHECK late-cards-invalid-tone
  assert.deepEqual(colors.slice(5), ['permission', 'permission', 'permission', 'permission', 'danger'])
})

test('按编号查看期间再次勾选仅当前会话，退出查询才回到初始会话范围', async (t) => {
  const p = await component(t)
  const id = 'da49a431-8af1-4e19-8084-20b734bf3149'
  await p.evaluate(async (id) => {
    window.queries = []
    await window.mount('workspace/OperationHistoryPanel.vue', {
      targets: [{ target: 'east', label: '东' }],
      initialTarget: 'east',
      initialThread: 'original',
      known: () => [],
      loadPage: async (target, q) => {
        queries.push(q)
        return {
          nextCursor: null,
          items: q.operationId
            ? [{ id, target, threadId: 'different', action: 'message', state: 'confirmed' }]
            : [],
        }
      },
    })
  }, id)
  const only = field(p, '仅当前会话')
  await only.uncheck()
  await field(p, '操作 ID').fill(id)
  await button(p, '按 ID 查询').click()
  const other = p.getByText('different', { exact: true })
  await other.waitFor()
  await only.check()
  await p.getByRole('article').getByText('已确认', { exact: true }).waitFor()
  assert.equal(await other.count(), 0)
  assert.equal(await p.getByRole('article').locator('code').innerText(), id)
  // CHECK late-receipt-recheck
  assert.deepEqual(await p.evaluate(() => queries.slice(-2)), [{ operationId: id }, { operationId: id }])
  await button(p, '返回列表').click()
  assert.deepEqual(await p.evaluate(() => JSON.parse(JSON.stringify(queries.at(-1)))), {
    threadId: 'original',
  })
  assert.equal(await other.count(), 0)
})
