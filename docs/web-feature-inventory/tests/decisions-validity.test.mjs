import { active, assert, button, component, emitted, mount, patch, test } from './harness.mjs'
import { gone, workbench } from './workbench.mjs'

const approval = {
  key: 'test',
  method: 'item/commandExecution/requestApproval',
  title: '测试审批',
  reason: '演示',
  options: ['accept', 'decline'],
  submitted: false,
  contextVersion: 'a'.repeat(64),
}
const question = {
  ...approval,
  method: 'item/tool/requestUserInput',
  title: '测试提问',
  questions: [{ id: 'q', header: '提问', question: '选择哪个？', isOther: true }],
  options: [],
}
const asyncOne = {
  ...question,
  method: 'agentMessage/asyncQuestion',
  blocking: false,
  dismissVersion: 'b'.repeat(64),
}

test('rejected payload shapes, duplicate identities, unsupported choices and invalid question metadata', async (t) => {
  const p = await component(t)
  const result = await p.evaluate(
    async ([approval, question, asyncOne]) => {
      const { normalizePendingRequests: normalize } = await import('/src/types.ts')
      const { interactionIssue, canDismissAsync, sameAnswerRequest, validContextVersion } =
        await import('/src/interactionWindows.ts')
      const mcp = {
        ...approval,
        method: 'mcpServer/elicitation/request',
        approvalKind: 'mcpTool',
        options: ['accept', 'cancel'],
      }
      const q = question.questions[0]
      const invalid = [
        { ...approval, key: '' },
        { ...approval, contextVersion: 'A'.repeat(64) },
        { ...approval, contextVersion: null },
        { ...approval, contextIssue: 'unsupported' },
        { ...approval, approvalKind: 'unknown' },
        { ...approval, method: 'unknown' },
        { ...approval, questions: [q] },
        { ...approval, options: [] },
        { ...approval, options: ['acceptAlways'] },
        { ...mcp, approvalKind: null },
        { ...mcp, options: ['accept'] },
        { ...mcp, options: ['cancel'] },
        { ...mcp, questions: [q] },
        { ...mcp, contextIncomplete: true },
        { ...mcp, options: ['accept', 'cancel', 'decline'] },
        { ...question, options: ['accept'] },
        { ...question, contextIncomplete: true },
        { ...question, questions: [] },
        { ...question, questions: [q, q] },
        { ...question, questions: [{ ...q, question: '' }] },
        { ...question, questions: [{ ...q, id: '' }] },
      ]
      const malformed = [
        {},
        [null],
        [{ ...approval, options: 'decline' }],
        [{ ...approval, approvalSource: 'anonymous' }],
        [{ ...approval, responseDisabled: 123 }],
        [{ ...approval, contextIncomplete: 0 }],
        [{ ...question, questions: [{ ...q, options: [{ label: 7 }] }] }],
        [approval, approval],
      ].map((list) => {
        try {
          normalize(list)
          return ''
        } catch (error) {
          return error.message
        }
      })
      const withoutAnswer = { ...asyncOne, contextVersion: null }
      return {
        malformed,
        invalid: invalid.map((obj) => !!interactionIssue(obj)),
        valid: [approval, mcp, question, asyncOne].map((obj) => interactionIssue(obj)),
        canClose: [
          asyncOne,
          withoutAnswer,
          question,
          { ...asyncOne, questions: [q, q] },
          { ...asyncOne, blocking: true },
          { ...asyncOne, dismissVersion: 'bad' },
        ].map(canDismissAsync),
        closeOnly: interactionIssue(withoutAnswer),
        version: [asyncOne.contextVersion, 'a'.repeat(63), 'A'.repeat(64), null].map(validContextVersion),
        same: [
          { dismissVersion: 'd'.repeat(64) },
          { contextVersion: 'f'.repeat(64) },
          { questions: [{ ...q, id: 'x' }] },
        ].map((next) => sameAnswerRequest(asyncOne, { ...asyncOne, ...next })),
      }
    },
    [approval, question, asyncOne],
  )
  // CHECK decisions-invalid
  assert.deepEqual(result.malformed, [...Array(7).fill('交互请求格式不兼容。'), '交互请求标识重复。'])
  assert.deepEqual(result.invalid, Array(21).fill(true))
  assert.deepEqual(result.valid, ['', '', '', ''])
  assert.deepEqual(result.canClose, [true, true, false, false, false, false])
  assert.deepEqual(result.version, [true, false, false, false])
  assert.equal(result.closeOnly, '当前暂不能作答。')
  assert.deepEqual(result.same, [true, false, false])
})

test('response preflight checks the complete displayed payload, scope state, permission, answer envelope and dismissal revision', async (t) => {
  const p = await component(t)
  const result = await p.evaluate(
    async ([approval, question, asyncOne]) => {
      const { requireCurrentInteraction: verify } = await import('/src/workspace/commandStore.ts')
      const yes = { choice: 'accept' },
        answer = { answers: { q: ['文本'] } },
        dismiss = { dismiss: true }
      const run = (display, body, current = display, permitted = true, ready = true) => {
        try {
          return verify(display, body, current ? [current] : [], permitted, ready)
        } catch (error) {
          return error.message
        }
      }
      return {
        allowed: [
          run(approval, yes),
          run(question, answer),
          run(asyncOne, answer, { ...asyncOne, dismissVersion: null }),
          run({ ...asyncOne, contextVersion: null }, dismiss),
        ],
        changed: [
          run(approval, yes, { ...approval, contextVersion: 'c'.repeat(64) }),
          run(asyncOne, dismiss, { ...asyncOne, dismissVersion: 'c'.repeat(64) }),
          run(asyncOne, dismiss, { ...asyncOne, questions: [] }),
        ],
        denied: [
          run(approval, yes, null),
          run(approval, yes, approval, true, false),
          run(approval, { choice: 'cancel' }),
          run({ ...approval, submitted: true }, yes),
          run({ ...approval, contextIncomplete: true }, yes),
          run({ ...approval, responseDisabled: true }, yes),
          run(approval, { ...yes, ...answer }),
          run(approval, yes, { ...approval, reason: '变化' }),
          run(asyncOne, answer, asyncOne, false),
          run(question, {}),
          run(asyncOne, { dismiss: false }),
          run(asyncOne, { ...answer, ...dismiss }),
          run(asyncOne, { ...yes, ...dismiss }),
          run(asyncOne, dismiss, { ...asyncOne, questions: [{ id: 'q', question: '改变' }] }),
        ],
      }
    },
    [approval, question, asyncOne],
  )
  // CHECK decisions-preflight
  assert.deepEqual(result.allowed, [
    approval.contextVersion,
    question.contextVersion,
    asyncOne.contextVersion,
    asyncOne.dismissVersion,
  ])
  assert.equal(result.changed[0], '本次操作未发送，请按最新内容操作。')
  assert.equal(result.changed[1], result.changed[0])
  assert.ok(result.changed[2].includes('重新核对'))
  assert.ok(result.denied.every((value) => /重新核对|未发送/.test(value)))
})

test('child approval shows root source and risk in banner, expanded review and keyboard decline', () =>
  workbench(async (ctx) => {
    const { page: p, controls, a, publish, versions, windowWrites } = ctx
    const request = {
      ...approval,
      approvalSource: 'subAgent',
      approvalKind: 'writeStdin',
      title: '子代理 · 向终端输入审批',
      command: '示例说明',
      cwd: '/fixture',
    }
    controls.windowFixtures = { east: [request], west: [] }
    Object.assign(a, { needsAttention: true, pendingCount: 1, pendingKeys: [request.key] })
    versions.east.revision++
    publish()
    const panel = p.locator('.interaction-window-stack')
    const kind = panel.locator('.interaction-tone-label')
    // CHECK decisions-child
    await panel.getByText('子代理 · 项目 A · east', { exact: true }).waitFor()
    // CHECK decisions-appearance
    assert.equal(await kind.innerText(), '高风险')
    await panel.locator('.interaction-banner-main').press('Enter')
    await active(panel.locator('.option.chosen'))
    assert.equal(await panel.locator('h2 .interaction-tone-label').innerText(), '高风险')
    assert.match(await panel.locator('.request-origin').getAttribute('title'), /项目 A · east .*shared/)
    await Promise.all([
      p.waitForResponse('**/interactions/test/responses'),
      panel.locator('.option').first().press('Space'),
    ])
    assert.equal(windowWrites[0].body.choice, 'decline')
    assert.equal(windowWrites[0].target, 'east')
  }))

test('compact approval risk band, status and focus do not take over a nonempty editor', async (t) => {
  const p = await component(t)
  const props = {
    title: '选择',
    subtitle: '测试设备',
    quickRequest: { ...approval, method: 'item/permissions/requestApproval' },
  }
  const outside = p.locator('#draft')
  await p.evaluate(() => {
    const holder = document.createElement('div')
    holder.className = 'composer-editor composer'
    holder.innerHTML = '<textarea class="composer-input" id="draft">有草稿</textarea>'
    document.body.prepend(holder)
    holder.firstChild.focus()
  })
  await mount(p, 'InteractionPanel.vue', props, ['close', 'quickAnswer', 'panelMode'])
  // CHECK decisions-focus-safe
  await active(outside)
  assert.equal(await p.locator('.interaction-tone-label').innerText(), '权限')
  await p.locator('.interaction-banner-main').click()
  await p.locator('.interaction-expanded').waitFor()
  await button(p, '收起交互面板').click()
  await active(outside)
  await p.locator('.interaction-banner-main').click()
  await outside.focus()
  // CHECK decisions-focus-collapse
  await gone(p.locator('.interaction-expanded'))
  await active(outside)
  assert.equal((await emitted(p)).filter(([k]) => k === 'quickAnswer').length, 0)
  await outside.fill('')
  await outside.evaluate((el) => el.setAttribute('data-composing', ''))
  await mount(p, 'InteractionPanel.vue', props, ['quickAnswer'])
  await active(outside)
  await outside.evaluate((el) => el.removeAttribute('data-composing'))
  await mount(p, 'InteractionPanel.vue', props, ['quickAnswer'])
  await active(button(p, '同意本次'))
  await patch(p, { statusText: '示例消息', disabled: true })
  assert.equal(await p.getByRole('status').innerText(), '示例消息')
  await p.locator('.interaction-banner-main').click()
  // CHECK decisions-expanded-status
  await p.getByText('正在提交…', { exact: true }).waitFor()
  assert.equal(await button(p, '关闭待处理交互').isDisabled(), true)
  await outside.evaluate((el) => el.remove())
  await button(p, '收起交互面板').click()
  await active(p.locator('.interaction-banner-main'))
})
