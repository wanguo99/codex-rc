import {
  assert,
  button,
  component,
  fixtureDeployment,
  focused,
  fromProject,
  mount,
  test,
} from '../harness.mjs'
import { gone, phone, tick, workbench } from '../workbench.mjs'

async function dismissGuard(layer, kind) {
  await layer.evaluate((el, kind) => {
    const event = (target, type, id) =>
      target.dispatchEvent(
        new PointerEvent(type, { pointerId: id, button: 0, isPrimary: true, bubbles: true }),
      )
    event(kind === 'mixed' ? el.querySelector('h2') : el, 'pointerdown', 3)
    if (kind === 'cancel') event(el, 'pointercancel', 3)
    event(el, 'pointerup', kind === 'id' ? 4 : 3)
    el.click()
  }, kind)
}

test('从工具栏再次放大流程图使用适应比例，退出手势取消后保留手动比例', async (t) => {
  const p = await component(t, phone)
  await mount(p, 'MessageContent.vue', {
    text: '~~~flowchart LR\nA[选择] --> B[生成] --> C[浏览] --> D[完成] --> E[结果]\n~~~',
  })
  const open = button(p.locator('.chart-bar'), '放大')
  const panel = p.getByRole('dialog', { name: '流程图' })
  const scrim = p.locator('.chart-reader')
  const percent = panel.locator('.zoom-reset')
  await open.click()
  await percent.waitFor()
  await tick(p)
  const fit = await percent.innerText()
  assert.ok(parseInt(fit, 10) < 100)
  await percent.click()
  for (const kind of ['mixed', 'id', 'cancel']) {
    await dismissGuard(scrim, kind)
    // CHECK path-mid-chart-guard
    assert.ok(await panel.isVisible())
    assert.equal(await percent.innerText(), '100%')
  }
  await scrim.click({ position: { x: 2, y: 2 } })
  await gone(panel)
  assert.ok(await focused(open))
  await open.click()
  await percent.waitFor()
  await tick(p)
  // CHECK path-mid-chart-fit
  assert.equal(await percent.innerText(), fit)
  await button(panel, '关闭流程图').click()
  await gone(panel)
  assert.ok(await focused(open))
})

test('超限原件转存待确认时工作目录改变，正反向 Tab 都只能停留在取消操作', () =>
  workbench(
    async ({ page: p, open, controls, versions, publish, commandWrites }) => {
      const posts = []
      await p.route('**/project-files?*', (r) => {
        posts.push(r.request().method())
        return r.abort()
      })
      await open()
      await p.locator('.attach-button:enabled').waitFor()
      const [picker] = await Promise.all([p.waitForEvent('filechooser'), button(p, '添加附件').tap()])
      await picker.setFiles({ name: 'fixture.txt', mimeType: 'text/plain', buffer: Buffer.alloc(9, 97) })
      const panel = p.getByRole('dialog', { name: '附件超限' })
      const upload = button(panel, '上传原文件')
      const cancel = button(panel, '取消')
      await upload.waitFor()
      assert.ok(await upload.isEnabled())
      const refreshed = p.waitForResponse('**/targets/east/threads/shared/control', { timeout: 15000 })
      controls.controlStatusOverride = { cwd: '/sample/updated' }
      versions.east.revision++
      publish()
      await refreshed
      await panel.locator('button.primary:disabled').waitFor()
      await cancel.focus()
      await p.keyboard.press('Tab')
      // CHECK path-mid-offer-forward
      assert.ok(await focused(cancel))
      await p.keyboard.press('Shift+Tab')
      // CHECK path-mid-offer-back
      assert.ok(await focused(cancel))
      assert.ok(await upload.isDisabled())
      await cancel.tap()
      await gone(panel)
      assert.deepEqual([posts, commandWrites], [[], []])
    },
    {
      ...phone,
      deployment: () => fixtureDeployment({ messageLimits: { textFileBytes: 5, projectFileBytes: 24 } }),
    },
  ))

for (const blocking of [undefined, false]) {
  test('需要处理但阻塞字段为' + String(blocking) + '时，核对勿扰前后的按键提示', () =>
    workbench(
      async ({ page: p, input, open, menu, commandWrites }) => {
        const control = p.waitForResponse('**/targets/east/threads/shared/control')
        await open()
        const view = (await (await control).json()).thread
        assert.equal(view.needsAttention, true)
        assert.equal(view.blockingAttention, blocking)
        const normal = 'Enter 发送 · Shift+Enter 换行'
        const before = blocking === false ? normal : '等待交互后发送 · Shift+Enter 换行'
        await p.getByPlaceholder(before, { exact: true }).waitFor()
        await input.fill('未发送的编辑')
        // CHECK path-mid-legacy-block
        assert.equal(await input.getAttribute('placeholder'), before)
        await button(p, '当前会话更多操作').click()
        const muted = menu.getByRole('switch', { name: '会话勿扰' })
        await muted.click()
        const after = blocking === false ? normal : '暂不可发送 · Shift+Enter 换行'
        await p.getByPlaceholder(after, { exact: true }).waitFor()
        // CHECK path-mid-legacy-muted
        assert.equal(await input.getAttribute('placeholder'), after)
        assert.equal(await input.inputValue(), '未发送的编辑')
        assert.deepEqual(commandWrites, [])
      },
      {},
      ({ controls }) => {
        controls.controlStatusOverride = { canSend: false, needsAttention: true, blockingAttention: blocking }
      },
    ),
  )
}

test('手机收起交互面板后依次切换第一及第二预览，不丢原输入，不抢答或展开其他题', () =>
  workbench(async (ctx) => {
    const { page: p, windowWrites, commandWrites } = ctx
    const { presentQuestions } = await fromProject('tests/workspace/question-cards.mjs')
    const questions = ['甲', '乙', '丙'].map((id) => ({
      id,
      header: '合成问题',
      question: '问题' + id,
      isOther: true,
      options: [],
    }))
    presentQuestions(ctx, questions, true)
    const stack = p.locator('.interaction-window-stack')
    const panel = stack.getByRole('region')
    const text = panel.getByPlaceholder('输入其他操作或答案')
    const enter = button(panel, '输入')
    const collapse = button(panel, '收起交互面板')
    const previews = stack.locator('.interaction-stack-preview')
    await panel.getByText('问题甲', { exact: true }).waitFor()
    await enter.tap()
    await text.fill('甲的草稿')
    await collapse.tap()
    await enter.waitFor()
    // CHECK path-mid-question-fold
    assert.ok(await focused(enter))
    assert.equal(await text.count(), 0)
    await previews.first().tap()
    await panel.getByText('问题乙', { exact: true }).waitFor()
    // CHECK path-mid-question-first
    assert.ok(await focused(panel))
    assert.ok(await enter.isVisible())
    assert.equal(await text.count(), 0)
    await enter.tap()
    assert.equal(await text.inputValue(), '')
    await text.fill('乙的草稿')
    await collapse.tap()
    await previews.nth(1).tap()
    await panel.getByText('问题甲', { exact: true }).waitFor()
    // CHECK path-mid-question-second
    assert.ok(await focused(panel))
    assert.ok(await enter.isVisible())
    assert.equal(await text.count(), 0)
    await enter.tap()
    // CHECK path-mid-question-back-a
    assert.equal(await text.inputValue(), '甲的草稿')
    await collapse.tap()
    await previews.first().tap()
    await enter.tap()
    // CHECK path-mid-question-back-b
    assert.equal(await text.inputValue(), '乙的草稿')
    assert.deepEqual([windowWrites, commandWrites], [[], []])
  }, phone))

test('手机标题栏直接开合工作计划保留编辑内容，返回同一按钮且只读一次计划', () =>
  workbench(async ({ page: p, open, input, a, versions, commandWrites }) => {
    const sections = []
    await p.route('**/targets/east/threads/shared/details*', (r) => {
      sections.push(new URL(r.request().url()).searchParams.get('section'))
      return r.fulfill({
        json: { targetId: 'east', epoch: versions.east.epoch, threadId: 'shared', thread: a },
      })
    })
    await open()
    await input.fill('手机原稿')
    const toggle = button(p.locator('.chat-header'), '工作计划')
    const panel = p.getByRole('dialog', { name: '工作计划' })
    await Promise.all([p.waitForResponse('**/threads/shared/details*'), toggle.tap()])
    await panel.waitFor()
    assert.equal(await toggle.getAttribute('aria-expanded'), 'true')
    await toggle.tap()
    await gone(panel)
    // CHECK path-mid-plan-title-close
    assert.ok(await focused(toggle))
    assert.equal(await toggle.getAttribute('aria-expanded'), 'false')
    assert.equal(await input.inputValue(), '手机原稿')
    assert.deepEqual(sections, ['plan'])
    assert.deepEqual(commandWrites, [])
  }, phone))

test('保留跨界或取消遮罩手势前的模型和权限选择，主动关闭后重新打开不沿用未提交项', () =>
  workbench(async ({ page: p, open, settingsWrites }) => {
    await open()
    const trigger = button(p.locator('.session-status-bar'), /模型与权限/)
    const panel = p.getByRole('dialog', { name: '模型与权限设置' })
    const scrim = p.locator('.modal-scrim').filter({ has: panel })
    const model = panel.locator('select').first()
    const profile = panel.locator('select').last()
    const current = async () => Promise.all([model.inputValue(), profile.inputValue()])
    const loaded = () => panel.locator('option[value="fixture-narrow"]').waitFor({ state: 'attached' })
    await trigger.click()
    await loaded()
    const initial = await current()
    await model.selectOption('fixture-next')
    await profile.selectOption('fixture-narrow')
    for (const kind of ['mixed', 'cancel', 'id']) {
      await dismissGuard(scrim, kind)
      // CHECK path-mid-preserve-model
      assert.deepEqual(await current(), ['fixture-next', 'fixture-narrow'])
      assert.deepEqual(settingsWrites, [])
    }
    await scrim.click({ position: { x: 3, y: 3 } })
    await gone(panel)
    await trigger.click()
    await loaded()
    // CHECK path-mid-discard-model
    assert.deepEqual(await current(), initial)
    assert.deepEqual(settingsWrites, [])
  }))
