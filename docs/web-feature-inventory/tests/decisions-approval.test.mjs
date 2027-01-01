import { active, assert, button, component, emitted, mount, patch, test } from './harness.mjs'
import { gone, tick, workbench } from './workbench.mjs'

const command = 'item/commandExecution/requestApproval'
const file = 'item/fileChange/requestApproval'
const permissions = 'item/permissions/requestApproval'
const mcp = 'mcpServer/elicitation/request'
const labels = {
  accept: '允许本次',
  acceptForSession: '本会话内允许',
  acceptAlways: '始终允许',
  decline: '拒绝',
  cancel: '拒绝并中断',
}
const explicit = ['accept', 'acceptForSession', 'decline', 'cancel']
const once = ['accept', 'decline', 'cancel']
const request = (kind, options, extra = {}) => ({
  key: 'synthetic-' + kind,
  method: command,
  title: '命令执行审批',
  reason: '示例理由',
  command: '示例命令',
  cwd: '/fixture',
  approvalKind: kind,
  options,
  submitted: false,
  contextVersion: 'a'.repeat(64),
  ...extra,
})
const kinds = [
  request('command', explicit),
  request('writeStdin', explicit, { title: '向终端输入审批' }),
  request('humanCommand', once, { title: '人工确认审批' }),
  request('network', once, {
    approvalKind: 'command',
    title: '网络访问审批',
    networkContext: { host: 'example.invalid', protocol: 'https' },
  }),
  request('file', explicit, {
    approvalKind: undefined,
    title: '文件修改审批',
    method: file,
    command: '',
    fileChanges: 'fixture.txt',
    diff: '+ 预期新增行',
  }),
  request('permissions', ['accept', 'decline'], {
    approvalKind: undefined,
    title: '权限申请',
    method: permissions,
    command: '',
    permissions: { fileSystem: { read: ['/fixture'] }, network: { enabled: true } },
  }),
  request('mcpTool', ['accept', 'acceptForSession', 'acceptAlways', 'cancel'], {
    title: 'MCP 工具审批 · 合成示例',
    method: mcp,
    command: '',
  }),
]
const panelProps = (quickRequest) => ({ title: '示例会话', subtitle: '示例环境', dock: true, quickRequest })
const cardProps = (request) => ({
  request,
  disabled: false,
  sourceSession: '演示会话',
  sourceThreadId: 'demo-id',
  sourceEnvironment: '演示环境',
})
const activate = (locator, kind) => (kind === 'click' ? locator.click() : locator.press(kind))

for (const inline of [false, true]) {
  test(
    'all offered approval values in ' +
      (inline ? 'inline' : 'expanded dock') +
      ' with pointer, Enter and Space',
    async (t) => {
      const p = await component(t)
      await p.evaluate((inline) => {
        const box = document.getElementById('app')
        box.className = inline ? 'inline-interaction' : 'dialog-body'
        box.style.cssText = 'position:relative;display:block;width:700px;height:620px;overflow:auto;'
      }, inline)
      for (const approval of kinds) {
        await mount(p, 'PendingCard.vue', cardProps(approval), ['answer'])
        const options = p.locator('.option-list button.option')
        const ordered = approval.options
          .filter((v) => ['decline', 'cancel'].includes(v))
          .concat(approval.options.filter((v) => v.startsWith('accept')))
        // CHECK decisions-order
        assert.deepEqual(
          await options.locator('span:nth-child(2)').allTextContents(),
          ordered.map((v) => (v === 'cancel' && approval.method === mcp ? '取消调用' : labels[v])),
        )
        assert.equal(await p.locator('.option.chosen').count(), approval.method === mcp ? 0 : 1)
        assert.equal(
          await p.locator('.request-approval-details[open]').count(),
          approval.method === mcp ? 1 : 0,
        )
        const answers = []
        for (const [i, value] of ordered.entries()) {
          for (const how of ['click', 'Enter', 'Space']) {
            await activate(options.nth(i), how)
            answers.push(['answer', { choice: value }])
            // CHECK decisions-choices
            assert.deepEqual(await emitted(p), answers, approval.key + ' ' + how + ' ' + value)
            assert.equal(await options.nth(i).getAttribute('aria-pressed'), 'true')
          }
        }
      }
    },
  )
}

test('quick actions prefer decline, distinguish MCP cancellation and exclude persistent consent', async (t) => {
  const p = await component(t)
  for (const approval of [
    ...kinds,
    ...kinds.slice(0, 5).map((r) => ({ ...r, options: ['accept', 'cancel'] })),
    request('command', ['decline']),
  ]) {
    await mount(p, 'InteractionPanel.vue', panelProps(approval), ['quickAnswer'])
    const allowed = approval.options.includes('accept')
    const decision = approval.options.includes('decline') ? 'decline' : 'cancel'
    const negative = button(p, approval.method === mcp ? '取消调用' : labels[decision])
    const accept = button(p, '同意本次')
    // CHECK decisions-quick
    assert.equal(await accept.count(), Number(allowed))
    assert.equal(await p.locator('.interaction-banner-buttons button').count(), allowed ? 3 : 2)
    if (allowed) await active(accept)
    const answers = []
    for (const how of ['click', 'Enter', 'Space']) {
      for (const [locator, value] of [[negative, decision], ...(allowed ? [[accept, 'accept']] : [])]) {
        await activate(locator, how)
        answers.push(['quickAnswer', approval.key, { choice: value }])
        // CHECK decisions-quick-actions
        assert.deepEqual(await emitted(p), answers)
      }
    }
  }
})

test('quick accept ignores repeated and composing Enter, invalid, stale and unoffered actions', async (t) => {
  const p = await component(t)
  const approval = kinds[0]
  await mount(p, 'InteractionPanel.vue', panelProps(approval), ['quickAnswer'])
  const accept = button(p, '同意本次')
  const prevented = await accept.evaluate((el) =>
    [{ repeat: true }, { isComposing: true }].map((flags) => {
      const event = new KeyboardEvent('keydown', { key: 'Enter', cancelable: true, bubbles: true, ...flags })
      el.dispatchEvent(event)
      return event.defaultPrevented
    }),
  )
  // CHECK decisions-quick-guards
  assert.deepEqual(prevented, [true, true])
  await patch(p, { quickRequest: { ...approval, contextIncomplete: true } })
  assert.ok(await accept.isDisabled())
  assert.ok(await button(p, '拒绝').isEnabled())
  for (const extra of [
    { submitted: true },
    { responseDisabled: true },
    { contextVersion: null },
    { options: ['accept', 'decline', 'unexpected'] },
  ]) {
    await patch(p, { quickRequest: { ...approval, ...extra } })
    assert.ok(await accept.isDisabled())
    assert.ok(await button(p, '拒绝').isDisabled())
  }
  await patch(p, { quickRequest: approval, quickAnswerDisabled: true })
  assert.ok(await accept.isDisabled())
  assert.deepEqual(await emitted(p), [])
})

test('projection of every supported approval kind to the authorized interaction response', () =>
  workbench(async (ctx) => {
    const { page: p, open, controls, versions, a, windowWrites, publish, commandWrites } = ctx
    await open()
    const panel = p.locator('.interaction-window-stack')
    const samples = ['acceptForSession', 'decline', 'cancel', 'accept', 'cancel', 'accept', 'acceptAlways']
    for (const [i, request] of kinds.entries()) {
      controls.windowFixtures = { east: [request], west: [] }
      Object.assign(a, {
        pendingKeys: [request.key],
        pendingCount: 1,
        needsAttention: true,
        blockingAttention: true,
      })
      versions.east.revision++
      publish()
      await button(panel, '查看详情').click()
      const details = panel.locator('.request-approval-details[open]')
      await details.waitFor()
      const choice = samples[i]
      await Promise.all([
        p.waitForResponse('**/interactions/' + request.key + '/responses'),
        button(panel, labels[choice]).click(),
      ])
      await gone(panel.locator('.request-card'))
      const result = windowWrites[i]
      // CHECK decisions-approval-wire
      assert.equal(result.key, request.key)
      assert.equal(result.target, 'east')
      assert.equal(result.body.choice, choice)
      assert.equal(result.body.contextVersion, request.contextVersion)
      assert.equal(result.body.connectionEpoch, 'east-epoch')
      assert.equal(result.body.answers, undefined)
      assert.equal(result.body.dismiss, undefined)
      assert.equal(commandWrites.length, 0)
    }
    assert.equal(new Set(windowWrites.map((row) => row.body.operationId)).size, kinds.length)
  }))

test('detail projection, bounded summary, missing contexts and very long exact bodies', async (t) => {
  const p = await component(t)
  const request = {
    ...kinds[4],
    environmentId: 'example-env',
    grantRoot: '/fixture/target',
    reason: '理由',
    networkContext: kinds[3].networkContext,
    permissions: kinds[5].permissions,
    approvalSource: 'subAgent',
    title: '子代理 · 文件修改审批',
  }
  await mount(p, 'PendingCard.vue', cardProps(request), ['answer'])
  const summary = p.locator('.request-approval-details summary')
  const content = p.locator('.request-full-body')
  // CHECK decisions-source
  assert.equal(
    await p.locator('.request-origin').getAttribute('title'),
    '来源会话：演示会话 · 演示环境 · ID: demo-id',
  )
  await p.getByText(request.title, { exact: true }).waitFor()
  assert.equal(await content.count(), 0)
  const preview = await p.locator('.request-preview').innerText()
  assert.match(preview, /网络访问请求.*权限申请.*查看详情/)
  assert.doesNotMatch(preview, /example\.invalid/)
  for (const how of ['click', 'Enter', 'Space']) {
    await activate(summary, how)
    await content.waitFor()
    // CHECK decisions-details
    assert.equal(await summary.innerText(), '收起详情')
    assert.equal(await p.locator('.request-preview').count(), 0)
    assert.equal(await content.locator('.request-reason').textContent(), request.reason)
    assert.match(await content.innerText(), /example-env/)
    assert.match(await content.innerText(), /\/fixture\/target/)
    assert.equal(await content.getByLabel('文件变更完整内容').textContent(), request.fileChanges)
    assert.equal(await content.getByLabel('Diff完整内容').textContent(), request.diff)
    assert.equal(
      await content.getByLabel('网络访问上下文完整内容').textContent(),
      JSON.stringify(request.networkContext, null, 2),
    )
    assert.equal(
      await content.getByLabel('权限申请完整内容').textContent(),
      JSON.stringify(request.permissions, null, 2),
    )
    await activate(summary, how)
    await gone(content)
    // CHECK decisions-details-close
    assert.equal(await summary.innerText(), '查看详情')
  }
  const long = '🌙'.repeat(4097)
  await patch(p, { request: { ...kinds[0], command: long, reason: long } })
  assert.equal(Array.from(await p.locator('.request-preview').innerText()).length, 118)
  await summary.click()
  for (const label of ['命令', '原因']) {
    const pre = p.getByLabel(label + '完整内容')
    // CHECK decisions-long
    assert.equal(await pre.textContent(), long)
    assert.equal(await pre.getAttribute('tabindex'), '0')
  }
  await patch(p, { request: { ...kinds[0], command: 'a'.repeat(8192), reason: 'b'.repeat(8192) } })
  assert.equal(await content.getByLabel('命令完整内容').getAttribute('tabindex'), null)
  assert.equal((await content.locator('.request-reason').textContent()).length, 8192)
  for (const [reason, pattern] of [
    ['missing', /尚未取得完整/],
    ['oversize', /超过完整/],
    ['unsupported', /暂不支持远程/],
  ]) {
    await patch(p, { request: { ...kinds[0], contextIncomplete: true, contextIssue: reason } })
    // CHECK decisions-incomplete
    assert.match(await p.locator('.request-content').innerText(), pattern)
    assert.equal(await p.locator('.option').count(), 2)
    assert.equal(await p.locator('.option:enabled').count(), reason === 'unsupported' ? 0 : 2)
    assert.equal(await p.locator('.option.chosen').count(), 0)
  }
  assert.deepEqual(await emitted(p), [])
})

test('summary and tone are based on declared scope and explicit kinds, not command text', async (t) => {
  const p = await component(t)
  const results = await p.evaluate(async (kinds) => {
    const { interactionTone: t } = await import('/src/interactionTone.ts')
    const { approvalSummary: s } = await import('/src/approvalPresentation.ts')
    const { questionSummary: q } = await import('/src/interactionWindows.ts')
    const broad = [
      '/',
      '/**',
      '~',
      '~/**',
      '$HOME',
      '/usr',
      '/etc/sample',
      '/home/example/**',
      '/proc/sample',
      '/opt',
      '/var',
      '/dev',
      '/*/all',
    ]
    const fs = (scope) => t({ permissions: { fileSystem: scope } })
    const tones = [
      t(),
      t({ command: '文本提到 /etc 和 /usr' }),
      ...kinds.map(t),
      t({ contextIncomplete: true }),
      t({ grantRoot: '/fixture/scoped' }),
      fs({ read: ['/fixture/scoped'] }),
      fs({ write: ['/etc/fixture'] }),
      fs({ entries: [{ access: 'read', path: { type: 'path', path: '/usr' } }] }),
      fs({ entries: [{ access: 'write', path: { type: 'glob_pattern', pattern: '/**' } }] }),
      fs({ entries: [{ access: 'read', path: { type: 'special', value: { kind: 'root' } } }] }),
    ]
    const sample = kinds[0]
    return {
      tones,
      broad: broad.map((grantRoot) => t({ grantRoot })),
      incomplete: s({ ...sample, contextIncomplete: true }),
      bounded: s({ ...sample, command: '文'.repeat(500) }),
      question: q({ questions: [{ question: '\n  和  平  ' + '雪'.repeat(257) }] }),
      mcp: s(kinds[6]),
      other: s({ method: 'other' }),
    }
  }, kinds)
  const ordinary = 'ordinary',
    permission = 'permission',
    danger = 'danger'
  // CHECK decisions-tone
  assert.deepEqual(results.tones, [
    ordinary,
    ordinary,
    ordinary,
    danger,
    permission,
    permission,
    permission,
    permission,
    permission,
    danger,
    permission,
    permission,
    danger,
    danger,
    danger,
    danger,
  ])
  assert.ok(results.broad.every((t) => t === danger))
  // CHECK decisions-summary
  assert.equal(results.incomplete, '审批上下文不完整，不能同意。')
  assert.equal(results.bounded, '命令：' + '文'.repeat(107) + '… · 查看详情')
  assert.equal(results.question, '和 平 ' + '雪'.repeat(80) + '…')
  assert.ok(results.mcp.startsWith(kinds[6].title))
  assert.equal(results.other, '')
})

test('the approval draft remembers a valid explicit choice and clears invalidated alternatives', async (t) => {
  const p = await component(t)
  const approval = kinds[0]
  await mount(p, 'PendingCard.vue', { ...cardProps(approval), draft: { choice: 'decline' } }, ['answer'])
  const selected = p.locator('.option.chosen span:nth-child(2)')
  // CHECK decisions-selection
  assert.equal(await selected.innerText(), '拒绝')
  await button(p, '本会话内允许').focus()
  await tick(p)
  assert.equal(await p.evaluate(() => window.props.draft.choice), 'acceptForSession')
  await patch(p, { request: { ...approval, options: once } })
  assert.equal(await selected.innerText(), '允许本次')
  await patch(p, { request: { ...approval, contextIncomplete: true, options: ['decline', 'cancel'] } })
  assert.equal(await selected.count(), 0)
  await mount(p, 'PendingCard.vue', { ...cardProps(approval), draft: { changed: true } }, ['answer'])
  assert.equal(await selected.count(), 0)
  await mount(p, 'PendingCard.vue', cardProps(kinds[6]), ['answer'])
  assert.equal(await selected.count(), 0)
  assert.deepEqual(await emitted(p), [])
})
