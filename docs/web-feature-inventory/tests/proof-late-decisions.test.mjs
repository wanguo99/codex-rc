import { active, assert, button, component, emitted, fromProject, mount, test } from './harness.mjs'
import { gone, workbench } from './workbench.mjs'

const approval = {
  key: 'sample',
  method: 'item/commandExecution/requestApproval',
  approvalKind: 'command',
  contextVersion: 'e'.repeat(64),
  options: ['accept', 'decline', 'cancel'],
  submitted: false,
  title: '示例审批',
  command: '演示动作',
  cwd: '/fixture/nested folder',
  reason: '仅用于界面检验',
}

test('第一个空输入框可以让出焦点，组字中和不可见页面保留原焦点', async (t) => {
  const p = await component(t)
  for (const state of ['ready', 'composing', 'hidden', 'disabled']) {
    await p.evaluate((state) => {
      document.querySelector('.composer-editor')?.remove()
      const editor = document.createElement('div')
      editor.className = 'composer-editor'
      const input = document.createElement('textarea')
      if (state === 'composing') input.dataset.composing = '1'
      editor.appendChild(input)
      document.body.prepend(editor)
      input.focus()
      Object.defineProperty(document, 'hidden', { configurable: true, value: state === 'hidden' })
    }, state)
    await mount(
      p,
      'InteractionPanel.vue',
      { title: '示例', subtitle: '测试', quickRequest: approval, quickAnswerDisabled: state === 'disabled' },
      ['quickAnswer'],
    )
    // CHECK proof-late-approval-focus
    await active(state === 'ready' ? button(p, '同意本次') : p.locator('.composer-editor textarea'))
    assert.deepEqual(await emitted(p), [])
  }
})

test('命令与工具审批原样保留字段，按原始片段和码点预算截短摘要', async (t) => {
  const p = await component(t)
  const details = p.locator('.request-full-body')
  await mount(p, 'PendingCard.vue', { request: approval, disabled: false }, ['answer'])
  const summary = p.locator('.request-approval-details summary')
  await summary.click()
  // CHECK proof-late-approval-cwd
  assert.equal(await details.locator('p.mono').textContent(), approval.cwd)
  assert.equal(await details.getByLabel('命令完整内容').textContent(), approval.command)
  const tool = {
    ...approval,
    method: 'mcpServer/elicitation/request',
    approvalKind: 'mcpTool',
    options: ['accept', 'cancel'],
    cwd: undefined,
    command: undefined,
    title: 'MCP 工具审批 · example.lookup',
    reason: '参数（合成）：index = 3',
  }
  await mount(p, 'PendingCard.vue', { request: tool, disabled: false }, ['answer'])
  // CHECK proof-late-approval-tool
  assert.equal(await summary.getAttribute('data-title'), tool.title)
  assert.equal(await details.locator('.request-reason').textContent(), tool.reason)
  assert.equal(await details.getByLabel('命令完整内容').count(), 0)
  assert.deepEqual(await emitted(p), [])
  const actual = await p.evaluate(
    async ([approval, tool]) => {
      const { approvalSummary } = await import('/src/approvalPresentation.ts')
      return [
        approvalSummary({
          ...tool,
          command: '动作',
          fileChanges: '文件',
          grantRoot: '范围',
          networkContext: {},
          permissions: {},
          cwd: '目录',
          reason: '理由',
        }),
        approvalSummary({ ...approval, command: 'A' + ' '.repeat(436) + 'B', cwd: '目录', reason: '理由' }),
        approvalSummary({ ...approval, command: '🌱'.repeat(107), cwd: undefined, reason: undefined }),
        approvalSummary({ ...approval, command: '🌱'.repeat(108), cwd: undefined, reason: undefined }),
      ]
    },
    [approval, tool],
  )
  // CHECK proof-late-approval-budget
  assert.deepEqual(actual, [
    tool.title +
      ' · 命令：动作 · 文件：文件 · 写入范围：范围 · 网络访问请求 · 权限申请 · 目录：目录 · 原因：理由… · 查看详情',
    '命令：A … · 查看详情',
    '命令：' + '🌱'.repeat(107),
    '命令：' + '🌱'.repeat(107) + '… · 查看详情',
  ])
})

test('紧凑浮窗在批次内逐题隐藏，最后一题整组收起，手工打开恢复未确认题', () =>
  workbench(async (ctx) => {
    const { page: p, windowWrites } = ctx
    const { presentQuestions } = await fromProject('tests/workspace/question-cards.mjs')
    const questions = ['甲', '乙'].map((id) => ({
      id,
      header: '分题',
      question: '问题' + id,
      isOther: true,
      options: [],
    }))
    presentQuestions(ctx, questions, true)
    const popup = p.locator('.interaction-window-stack')
    const region = popup.getByRole('region')
    const close = button(region, '关闭待处理交互')
    const title = region.locator('.interaction-banner-title')
    const activate = (item, how) => (how === 'click' ? item.click() : item.press(how))
    for (const how of ['click', 'Enter', 'Space']) {
      await region.getByText('问题甲', { exact: true }).waitFor()
      // CHECK proof-late-approval-announce
      assert.match(await region.getAttribute('aria-label'), /1\/2 · 项目 A · east/)
      assert.equal(await title.getAttribute('aria-live'), 'polite')
      assert.equal(await title.innerText(), '项目 A · east')
      assert.equal(await region.locator('.red-dot').getAttribute('aria-hidden'), 'true')
      await activate(close, how)
      await region.getByText('问题乙', { exact: true }).waitFor()
      // CHECK proof-late-approval-hide
      assert.equal(await region.getAttribute('aria-label'), '待处理交互')
      assert.equal(await popup.locator('.interaction-stack-preview').count(), 0)
      assert.equal(await popup.getByText('问题甲', { exact: true }).count(), 0)
      await activate(close, how)
      await gone(popup)
      await button(p, '快捷处理 项目 A').click()
      await region.getByText('问题甲', { exact: true }).waitFor()
      assert.equal(await popup.locator('.interaction-stack-preview').count(), 1)
      assert.deepEqual(windowWrites, [])
    }
  }))
