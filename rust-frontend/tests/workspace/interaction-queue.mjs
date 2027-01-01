import assert from 'node:assert/strict'
import test from 'node:test'
import { withWorkspaceFixture } from './fixture.mjs'
import { loginWorkspace } from './login.mjs'

const button = (root, name) => root.getByRole('button', { name, exact: true })
const phone = { hasTouch: true, viewport: { width: 390, height: 820 } }
const tick = (page) =>
  page.evaluate(() => new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(done))))
const untouched = (ctx) =>
  assert.deepEqual([ctx.commandWrites, ctx.interactionWrites, ctx.windowWrites], [[], [], []])
async function activate(node, method) {
  if (method === 'tap') return node.tap()
  if (method === 'click') return node.click()
  await node.focus()
  await node.press(method)
}

async function start(ctx, mode) {
  const { a, page, controls, versions, sessionRow } = ctx
  page.setDefaultTimeout(8500)
  ctx.updateAttention(false, undefined, false)
  await loginWorkspace(ctx)
  await sessionRow('项目 A').locator('.thread-row').click()
  await page.getByText('项目 A 最近消息', { exact: true }).waitFor()
  const blocker = {
    key: 'approve',
    title: '请核对审批',
    reason: '',
    submitted: false,
    method: 'item/commandExecution/requestApproval',
    options: ['accept', 'decline'],
    command: 'echo fixture',
    contextVersion: 'd'.repeat(64),
  }
  const item = {
    key: 'future',
    title: '填写答案',
    method: 'agentMessage/asyncQuestion',
    options: [],
    reason: '',
    blocking: false,
    responseDisabled: true,
    submitted: false,
    contextVersion: mode === 'missing' ? null : 'f'.repeat(64),
    dismissVersion: 'b'.repeat(64),
    questions: [
      {
        id: 'q',
        header: '说明',
        question: '请确认先后次序',
        isOther: true,
        options: [{ label: '先做甲' }, { label: '先做乙' }],
      },
    ],
  }
  function publish(items) {
    controls.windowFixtures = { east: items, west: [] }
    Object.assign(a, {
      needsAttention: !!items.length,
      blockingAttention: items.includes(blocker),
      pendingKeys: items.map((i) => i.key),
      pendingCount: items.length,
    })
    versions.east.revision++
    ctx.publish()
  }
  const stack = page.locator('.interaction-window-stack')
  const panel = mode === 'inline' ? page.locator('.reader-inline-interaction') : stack
  const input = panel.getByRole('textbox', { name: '说明：其他操作或答案' })
  const preview = stack.getByRole('button', { name: /^显示 请确认先后次序/ })
  const queue = button(panel, '排队提交')
  const cancel = button(stack, '取消排队')
  const bubble = page.locator('.message.user').filter({ hasText: '待提交的原答案' })
  const queued = bubble.getByRole('status', { name: '已排队，等待发送' })
  async function open() {
    if (mode !== 'inline') {
      if (mode !== 'alone') await activate(preview, mode === 'tap' ? 'tap' : 'click')
      await activate(button(stack, '输入'), mode === 'tap' ? 'tap' : 'click')
    }
    await input.waitFor()
  }
  publish(mode === 'alone' ? [item] : [blocker, item])
  await open()
  return { item, blocker, publish, open, panel, input, queue, cancel, bubble, queued }
}

for (const [mode, number] of [
  ['alone', 496],
  ['missing', 497],
  ['inline', 498],
]) {
  test('W18-' + number + ' a blocked answer cannot be queued · ' + mode, () =>
    withWorkspaceFixture(
      async (ctx) => {
        const { queue, cancel, input, panel } = await start(ctx, mode)
        assert.equal(await input.isDisabled(), true)
        assert.equal(await queue.count(), 0)
        assert.equal(await cancel.count(), 0)
        assert.match(await panel.innerText(), /当前会话暂不接受答案/)
        untouched(ctx)
      },
      mode === 'inline' ? { personal: { revision: 1, settings: { autoInteractionPopup: false } } } : {},
    ),
  )
}
for (const method of ['click', 'Enter', 'Space', 'input', 'tap']) {
  test('W18-495/499–506/509–511/535 queue and cancel retain the original answer · ' + method, () =>
    withWorkspaceFixture(
      async (ctx) => {
        const { page } = ctx
        const { queue, cancel, input, panel, bubble, queued, open } = await start(ctx, method)
        assert.match(await panel.innerText(), /可先填写答案，排队后将在会话可接收时发送/)
        assert.equal(await queue.isDisabled(), true)
        if (!['input', 'tap'].includes(method)) {
          const select = button(panel, '先做乙')
          await activate(select, method)
          assert.equal(await input.inputValue(), '先做乙')
          assert.equal(await select.getAttribute('aria-pressed'), 'true')
          assert.equal(await select.locator('.option-indicator').innerText(), '✓')
          assert.equal(await cancel.count(), 0)
          untouched(ctx)
        }
        await input.fill('待提交的原答案')
        if (method === 'input') await input.press('Enter')
        else await activate(queue, method)
        await cancel.waitFor()
        await queued.waitFor()
        assert.equal(await queued.isVisible(), true)
        assert.equal(await queued.getAttribute('data-state'), 'queued')
        assert.equal(await queued.locator('svg circle').isVisible(), true)
        assert.equal(await queued.locator('svg path').isVisible(), true)
        assert.equal(await queued.getByRole('button').count(), 0)
        assert.equal(await input.count(), 0)
        assert.equal(
          await panel.locator('.interaction-deferred-answer [role=status]').getAttribute('title'),
          '项目 A',
        )
        assert.match(
          await panel.locator('.interaction-deferred-answer').innerText(),
          /答案将在会话可接收时发送/,
        )
        assert.match(await bubble.innerText(), /请确认先后次序/)
        assert.equal(await button(panel, '关闭异步提问').count(), 0)
        untouched(ctx)
        await activate(cancel, method === 'input' ? 'click' : method)
        await bubble.waitFor({ state: 'detached' })
        assert.equal(await bubble.count(), 0)
        assert.equal(await cancel.count(), 0)
        await open()
        assert.equal(await input.inputValue(), '待提交的原答案')
        assert.equal(await queue.isEnabled(), true)
        await tick(page)
        untouched(ctx)
      },
      method === 'tap' ? phone : {},
    ),
  )
}
for (const mode of ['release', 'version', 'content', 'removed', 'done']) {
  test(
    'W18-512/515/516/518–520/522 queued answer revalidation without submitting the independent approval · ' +
      mode,
    () =>
      withWorkspaceFixture(async (ctx) => {
        const { page, windowWrites } = ctx
        const { publish, blocker, item, input, queue, cancel, queued, bubble, panel } = await start(ctx, mode)
        await input.fill('待提交的原答案')
        await queue.click()
        await queued.waitFor()
        assert.equal(await cancel.count(), 1)
        untouched(ctx)
        const current = { ...item, responseDisabled: false, dismissVersion: 'e'.repeat(64) }
        if (mode === 'version') current.contextVersion = 'c'.repeat(64)
        if (mode === 'content') current.questions = [{ ...item.questions[0], question: '变更后的问题' }]
        const sent =
          mode === 'release'
            ? page.waitForResponse('**/targets/east/threads/shared/interactions/future/responses')
            : undefined
        publish(mode === 'done' ? [] : mode === 'removed' ? [blocker] : [current])
        await cancel.waitFor({ state: 'detached' })
        if (sent) {
          await sent
          assert.equal(windowWrites.length, 1)
          const { key, target, body } = windowWrites[0]
          assert.equal(key, 'future')
          assert.equal(target, 'east')
          assert.equal(body.contextVersion, item.contextVersion)
          assert.equal(body.connectionEpoch, ctx.versions.east.epoch)
          assert.deepEqual(body.answers, { q: ['待提交的原答案'] })
          assert.equal(body.dismiss, undefined)
        } else {
          await bubble.waitFor({ state: 'detached' })
          assert.equal(await bubble.count(), 0)
          assert.equal(await cancel.count(), 0)
          if (mode === 'done') {
            await panel.waitFor({ state: 'detached' })
            assert.equal(await panel.count(), 0)
          } else if (mode === 'removed') {
            assert.equal(await button(panel, '同意本次').isEnabled(), true)
          } else {
            await button(panel, '输入').click()
            await panel.getByText('排队答案未发送，请按最新内容作答。', { exact: true }).waitFor()
            assert.equal(await input.inputValue(), '')
            assert.equal(await button(panel, '提交答案').isDisabled(), true)
            assert.equal(await button(panel, '找回之前的答案').count(), mode === 'version' ? 1 : 0)
          }
          await tick(page)
          untouched(ctx)
        }
      }),
  )
}

// A malformed server snapshot may reuse a signature for different content.
// Exercise this boundary without ever sending an approval.
for (const inline of [false, true]) {
  for (const question of [false, true]) {
    test(
      'W18-734/737 reused version clears stale ' +
        (question ? 'text' : 'approval selection') +
        ' · ' +
        (inline ? 'inline' : 'dock'),
      () =>
        withWorkspaceFixture(
          async (ctx) => {
            const { page, controls, sessionRow, versions } = ctx
            page.setDefaultTimeout(8500)
            const original = {
              key: 'same-request',
              title: '测试请求',
              reason: '',
              submitted: false,
              contextVersion: 'a'.repeat(64),
              ...(question
                ? {
                    method: 'item/tool/requestUserInput',
                    options: [],
                    questions: [{ id: 'q', header: '说明', question: '原始问题', isOther: true }],
                  }
                : {
                    method: 'item/commandExecution/requestApproval',
                    command: '原始命令',
                    options: ['accept', 'decline'],
                  }),
            }
            controls.windowFixtures = { east: [], west: [original] }
            await loginWorkspace(ctx)
            const panel = page.locator(inline ? '.reader-inline-interaction' : '.interaction-dock')
            if (inline) await sessionRow('项目 B').locator('.thread-row').click()
            else await button(panel, question ? '输入' : '查看详情').click()
            const card = panel.locator('.request-card')
            const input = card.getByRole('textbox', { name: '说明：其他操作或答案' })
            const decline = button(card, '拒绝')
            if (question) {
              await input.fill('修改前的草稿')
              assert.equal(await input.inputValue(), '修改前的草稿')
            } else {
              if (inline) await card.locator('summary').click()
              await card.getByText('原始命令', { exact: true }).waitFor()
              await decline.focus()
              assert.equal(await decline.getAttribute('aria-pressed'), 'true')
            }
            untouched(ctx)
            const next = structuredClone(original)
            if (question) next.questions[0].question = '变化后的问题'
            else next.command = '变化后的命令'
            controls.windowFixtures = { east: [], west: [next] }
            versions.west.revision++
            ctx.publish()
            await card.getByText(question ? '变化后的问题' : '变化后的命令', { exact: true }).waitFor()
            await tick(page)
            if (question) {
              assert.equal(await input.inputValue(), '')
              assert.equal(await button(card, '提交答案').isDisabled(), true)
              assert.equal(await button(card, '找回之前的答案').count(), 0)
            } else {
              assert.equal(await decline.getAttribute('aria-pressed'), 'false')
              assert.equal(await card.locator('.option.chosen').count(), 0)
            }
            await page.keyboard.press('Enter')
            await tick(page)
            assert.equal(await card.isVisible(), true)
            untouched(ctx)
          },
          inline ? { personal: { revision: 1, settings: { autoInteractionPopup: false } } } : {},
        ),
    )
  }
}
