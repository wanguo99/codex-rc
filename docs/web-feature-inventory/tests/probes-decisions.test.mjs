import { assert, button, fromProject, test } from './harness.mjs'
import { gone, phone, workbench } from './workbench.mjs'

test('手机点两条预览和余项提示分别定位对应问题，可收起当前项且不提交', () =>
  workbench(async (ctx) => {
    const { page: p, windowWrites, commandWrites } = ctx
    const { presentQuestions } = await fromProject('tests/workspace/question-cards.mjs')
    const questions = ['甲', '乙', '丙', '丁'].map((id) => ({
      id,
      header: '合成问题',
      question: '选择' + id,
      isOther: true,
      options: [],
    }))
    presentQuestions(ctx, questions, true)
    const stack = p.locator('.interaction-window-stack')
    const panel = stack.getByRole('region')
    const selected = (key) => panel.getByText('选择' + key, { exact: true })
    const previews = stack.locator('.interaction-stack-preview')
    const more = stack.getByText('另有 1 项', { exact: true })
    await selected('甲').waitFor()
    await previews.first().tap()
    // CHECK probe-decision-touch-next
    await selected('乙').waitFor()
    assert.ok(await previews.first().getByText('选择丙', { exact: true }).isVisible())
    await previews.nth(1).tap()
    // CHECK probe-decision-touch-second
    await selected('丁').waitFor()
    assert.ok(await previews.first().getByText('选择甲', { exact: true }).isVisible())
    await more.tap()
    // CHECK probe-decision-more-in-preview
    await selected('乙').waitFor()
    assert.equal(await previews.count(), 2)
    await button(panel, '关闭待处理交互').tap()
    // CHECK probe-decision-touch-hide-one
    await gone(more)
    assert.equal(await stack.getByText('选择乙', { exact: true }).count(), 0)
    assert.equal(await previews.count(), 2)
    assert.deepEqual([windowWrites, commandWrites], [[], []])
  }, phone))

test('手机同会话有审批时排队异步答案，点取消移走暂存气泡，重新打开仍保留草稿', () =>
  workbench(async ({ page: p, a, controls, versions, publish, open, windowWrites, commandWrites }) => {
    await open()
    await p.getByText('项目 A 最近消息', { exact: true }).waitFor()
    const approval = {
      key: 'sample-review',
      title: '样例审批',
      method: 'item/commandExecution/requestApproval',
      reason: '',
      options: ['accept', 'decline'],
      submitted: false,
      command: 'example',
      cwd: '/demo',
      contextIncomplete: false,
    }
    const question = {
      key: 'sample-answer',
      title: '样例提问',
      method: 'agentMessage/asyncQuestion',
      reason: '',
      options: [],
      submitted: false,
      blocking: false,
      responseDisabled: true,
      dismissVersion: 'd'.repeat(64),
      questions: [{ id: 'sample', header: '补充', question: '合成说明', isOther: true }],
    }
    controls.windowFixtures = { east: [approval, question], west: [] }
    Object.assign(a, { needsAttention: true, pendingKeys: [approval.key, question.key], pendingCount: 2 })
    versions.east.revision++
    publish()
    const stack = p.locator('.interaction-window-stack')
    const preview = button(stack, /^显示 合成说明/)
    const field = stack.getByRole('textbox', { name: '补充：其他操作或答案' })
    const cancel = button(stack, '取消排队')
    const bubble = p.locator('.message.user').filter({ hasText: '仅本页待发' })
    await preview.tap()
    await button(stack, '输入').tap()
    await field.fill('仅本页待发')
    await button(stack, '排队提交').tap()
    // CHECK probe-decision-touch-enqueue
    await bubble.getByRole('status', { name: '已排队，等待发送' }).waitFor()
    assert.equal(await button(stack, '关闭异步提问').count(), 0)
    assert.deepEqual([windowWrites, commandWrites], [[], []])
    await cancel.tap()
    // CHECK probe-decision-touch-cancel-queue
    await gone(bubble)
    await gone(cancel)
    await preview.tap()
    await button(stack, '输入').tap()
    assert.equal(await field.inputValue(), '仅本页待发')
    await button(stack, '收起异步提问').tap()
    // CHECK probe-decision-touch-local-close
    await gone(field)
    await button(stack, '同意本次').waitFor()
    assert.deepEqual([windowWrites, commandWrites], [[], []])
  }, phone))
