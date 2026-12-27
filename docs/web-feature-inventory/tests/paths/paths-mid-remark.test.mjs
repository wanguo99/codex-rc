import { assert, button, component, emitted, focused, mount, patch, test } from '../harness.mjs'
import { workbench } from '../workbench.mjs'
import { progress } from '../refresh-plan-progress.mjs'
const modifiers = ['Shift', 'Control', 'Alt', 'Meta']
const prompt = {
  key: 'question',
  method: 'item/tool/requestUserInput',
  title: '选择或填写',
  options: [],
  submitted: false,
  contextVersion: 'a'.repeat(64),
  questions: [
    {
      id: 'one',
      header: '示例',
      question: '选一项或自行填写',
      isOther: true,
      options: [{ label: '甲' }, { label: '乙' }],
    },
  ],
}
const approval = {
  key: 'approval',
  method: 'item/commandExecution/requestApproval',
  title: '模拟审批',
  options: ['accept', 'decline'],
  submitted: false,
  contextVersion: 'b'.repeat(64),
}

async function panel(t, inline) {
  const p = await component(t)
  await p.evaluate((inline) => {
    const host = document.getElementById('app')
    host.className = inline ? 'inline-interaction-body' : 'dialog-body'
    if (inline) host.parentElement.className = 'inline-interaction'
    host.style.cssText = 'position:relative;display:block;width:600px;height:560px;overflow:auto'
    document.addEventListener(
      'keydown',
      (e) => {
        if (['Enter', ' ', 'ArrowDown', 'ArrowUp'].includes(e.key)) window.keyState = { e, bubbled: false }
      },
      true,
    )
    document.addEventListener('keydown', (e) => {
      if (e === window.keyState?.e) window.keyState.bubbled = true
    })
  }, inline)
  return p
}

async function modified(p, el, modifier, key) {
  await p.evaluate(() => {
    window.keyState = null
  })
  await el.press(modifier + '+' + key)
  const consumed = await p.evaluate((modifier) => {
    const { e, bubbled } = window.keyState
    return [e.key, e.getModifierState(modifier), e.defaultPrevented, bubbled]
  }, modifier)
  assert.deepEqual(consumed, [key === 'Space' ? ' ' : key, true, true, false])
}

const draw = (p, request) =>
  mount(p, 'PendingCard.vue', { request, disabled: false, sourceEnvironment: '示例' }, ['answer'])

for (const inline of [false, true]) {
  const location = inline ? '内嵌' : '浮窗'
  test(location + '自填题的组合回车确认原文，空白被消费但不提交', async (t) => {
    const p = await panel(t, inline)
    const answer = p.getByPlaceholder('输入其他操作或答案')
    for (const modifier of modifiers) {
      await draw(p, prompt)
      await answer.fill('    ')
      await modified(p, answer, modifier, 'Enter')
      // CHECK path-mid-chord-empty
      assert.deepEqual(await emitted(p), [])
      const text = '  ' + modifier + ' 示例 '
      await answer.fill(text)
      await modified(p, answer, modifier, 'Enter')
      // CHECK path-mid-chord-text
      assert.deepEqual(await emitted(p), [['answer', { answers: { one: [text] } }]])
      assert.equal(await answer.inputValue(), text)
    }
  })

  test(location + '审批组选中项可用组合回车确认，指定按钮可用组合空格确认', async (t) => {
    const p = await panel(t, inline)
    for (const modifier of modifiers) {
      await draw(p, approval)
      const group = p.getByRole('group', { name: '审批选项' })
      await modified(p, group, modifier, 'Enter')
      // CHECK path-mid-chord-group
      assert.deepEqual(await emitted(p), [['answer', { choice: 'accept' }]])
      await draw(p, approval)
      const decline = group.locator('button').first()
      assert.match(await decline.innerText(), /拒绝/)
      await modified(p, decline, modifier, 'Space')
      // CHECK path-mid-chord-button
      assert.deepEqual(await emitted(p), [['answer', { choice: 'decline' }]])
    }
  })

  test(location + '问题组按组合方向键仅移动焦点，组合回车和空格提交选中的候选', async (t) => {
    const p = await panel(t, inline)
    const group = p.locator('.option-list')
    const options = group.locator('button')
    for (const modifier of modifiers) {
      await draw(p, prompt)
      await modified(p, group, modifier, 'ArrowDown')
      // CHECK path-mid-chord-down
      assert.ok(await focused(options.first()))
      assert.deepEqual(await emitted(p), [])
      await modified(p, options.first(), modifier, 'ArrowUp')
      // CHECK path-mid-chord-up
      assert.ok(await focused(options.last()))
      assert.deepEqual(await emitted(p), [])
      await modified(p, options.last(), modifier, 'Enter')
      // CHECK path-mid-chord-pick-enter
      assert.deepEqual(await emitted(p), [['answer', { answers: { one: ['乙'] } }]])
      await draw(p, prompt)
      await modified(p, options.first(), modifier, 'Space')
      // CHECK path-mid-chord-pick-space
      assert.deepEqual(await emitted(p), [['answer', { answers: { one: ['甲'] } }]])
    }
  })
}

test('同轮空快照保留最近执行项，失去本轮快照后只保留已读执行页', async (t) => {
  const p = await component(t)
  await p.evaluate(async () => {
    const entry = (id, text) => ({ id, type: 'mcpToolCall', status: 'completed', text })
    window.loads = 0
    await window.mount('TurnActivity.vue', {
      connected: true,
      inlineOutput: true,
      liveItems: [entry('current', '实时甲')],
      loadPage: async () => {
        window.loads++
        return { items: [entry('page', '执行页')], nextCursor: null }
      },
    })
  })
  const items = p.locator('.turn-activity .tool-item')
  await items.nth(1).waitFor()
  await patch(p, { liveItems: [] })
  // CHECK path-mid-empty-snapshot
  assert.equal(await items.count(), 2)
  assert.match(await items.last().innerText(), /实时甲/)
  await patch(p, { liveItems: [{ id: 'next', type: 'mcpToolCall', status: 'completed', text: '实时乙' }] })
  assert.equal(await items.count(), 3)
  await patch(p, { liveItems: undefined })
  // CHECK path-mid-unset-snapshot
  assert.equal(await items.count(), 1)
  assert.match(await items.first().innerText(), /执行页/)
  assert.equal(await p.evaluate(() => window.loads), 1)
})

const whileActive = (run) =>
  workbench(run, {}, ({ a }) => Object.assign(a, { status: 'active', activeTurnId: 'sample' }))
const stopPrompt = (page) => page.getByRole('dialog', { name: '停止当前任务？' })

test('图片查看器的关闭按钮反向 Tab 离开浮层，外部焦点上的 Escape 不关闭图片', () =>
  whileActive(async ({ page: p, open, input, commandWrites }) => {
    await p.setViewportSize({ width: 880, height: 860 })
    await open()
    const fold = p.locator('.session-status-bar .status-fold')
    await fold.waitFor()
    await p.locator('.composer-stop:enabled').waitFor()
    await input.fill('合成草稿')
    const png = await p.evaluate(() => document.createElement('canvas').toDataURL('image/png').split(',')[1])
    const [chooser] = await Promise.all([p.waitForEvent('filechooser'), button(p, '添加附件').click()])
    await chooser.setFiles({
      name: '合成图片.png',
      mimeType: 'image/png',
      buffer: Buffer.from(png, 'base64'),
    })
    const thumb = p.locator('.composer .attachment-thumb')
    await thumb.press('Enter')
    const viewer = p.locator('.image-viewer')
    const closer = button(viewer, '关闭图片预览')
    await closer.waitFor()
    assert.ok(await focused(closer))
    await p.keyboard.press('Shift+Tab')
    // CHECK path-mid-image-tab-back
    assert.ok(await focused(fold))
    assert.ok(await viewer.isVisible())
    await p.keyboard.press('Enter')
    // CHECK path-mid-image-status-open
    assert.equal(await fold.getAttribute('aria-expanded'), 'true')
    assert.ok(await viewer.isVisible())
    await p.keyboard.press('Space')
    // CHECK path-mid-image-status-close
    assert.equal(await fold.getAttribute('aria-expanded'), 'false')
    await p.keyboard.press('Escape')
    // CHECK path-mid-image-external-stop
    assert.equal(await stopPrompt(p).count(), 0)
    // CHECK path-mid-image-external-escape
    assert.ok(await viewer.isVisible())
    assert.equal(await input.inputValue(), '合成草稿')
    assert.equal(commandWrites.length, 0)
    await p.keyboard.press('Tab')
    // CHECK path-mid-image-tab-forward
    assert.ok(await focused(closer))
    await p.keyboard.press('Escape')
    await viewer.waitFor({ state: 'hidden' })
    assert.ok(await focused(thumb))
  }))

test('常用提示词带修饰键的上下箭头仍按按钮排序，并保存到账号', () =>
  workbench(
    async ({ page: p, open, commandWrites, promptLibraries }) => {
      await open()
      await Promise.all([p.waitForResponse('**/prompts'), button(p, '常用提示词').click()])
      const pick = p.locator('.template-choice').filter({ hasText: '账号收藏' })
      const reorder = async (keys) => {
        await p.locator('.template-remove:enabled').first().waitFor()
        await Promise.all([
          p.waitForResponse((r) => r.url().endsWith('/prompts') && r.request().method() === 'PUT'),
          pick.press(keys),
        ])
      }
      for (const modifier of modifiers) {
        await reorder(modifier + '+ArrowDown')
        // CHECK path-mid-prompt-next
        assert.deepEqual(promptLibraries[0].items, ['第二条', '账号收藏'])
        await reorder(modifier + '+ArrowUp')
        // CHECK path-mid-prompt-prev
        assert.deepEqual(promptLibraries[0].items, ['账号收藏', '第二条'])
      }
      assert.equal(commandWrites.length, 0)
      assert.equal(promptLibraries[0].revision, 8)
    },
    {},
    ({ promptLibraries }) => {
      promptLibraries[0].items.push('第二条')
    },
  ))

test('常用提示词弹窗内反向 Tab 进入原工作台，外部 Esc 保留弹窗', () =>
  whileActive(async ({ page: p, open, input, commandWrites }) => {
    await p.setViewportSize({ width: 880, height: 860 })
    await open()
    const fold = p.locator('.session-status-bar .status-fold')
    await fold.waitFor()
    await p.locator('.composer-stop:enabled').waitFor()
    await input.fill('另一份合成草稿')
    await button(p, '常用提示词').click()
    const popup = p.locator('.template-dialog')
    await popup.locator('.template-choice').first().waitFor()
    await button(popup, '清空常用提示词').press('Shift+Tab')
    // CHECK path-mid-prompt-tab-back
    assert.ok(await focused(fold))
    await p.keyboard.press('Enter')
    // CHECK path-mid-prompt-status-open
    assert.equal(await fold.getAttribute('aria-expanded'), 'true')
    assert.ok(await popup.isVisible())
    await p.keyboard.press('Space')
    // CHECK path-mid-prompt-status-close
    assert.equal(await fold.getAttribute('aria-expanded'), 'false')
    await p.keyboard.press('Escape')
    // CHECK path-mid-prompt-external-stop
    assert.equal(await stopPrompt(p).count(), 0)
    // CHECK path-mid-prompt-external-escape
    assert.ok(await popup.isVisible())
    assert.equal(commandWrites.length, 0)
    assert.equal(await input.inputValue(), '另一份合成草稿')
    await p.keyboard.press('Tab')
    // CHECK path-mid-prompt-tab-forward
    assert.ok(await focused(button(popup, '清空常用提示词')))
    await p.keyboard.press('Escape')
    await popup.waitFor({ state: 'hidden' })
  }))

test('工作计划浮窗自身聚焦时，带修饰键的四向移动和 Home 仍更新浮窗布局', async (t) => {
  const p = await component(t)
  await progress(p, { section: 'plan' })
  const dialog = p.locator('.plan-window')
  const position = () => dialog.evaluate((el) => [el.offsetLeft, el.offsetTop])
  const [x, y] = await position()
  for (const modifier of modifiers) {
    await dialog.press(modifier + '+ArrowLeft')
    // CHECK path-mid-plan-left
    assert.deepEqual(await position(), [x - 24, y])
    await dialog.press(modifier + '+ArrowUp')
    // CHECK path-mid-plan-up
    assert.deepEqual(await position(), [x - 24, y - 24])
    await dialog.press(modifier + '+ArrowRight')
    // CHECK path-mid-plan-right
    assert.deepEqual(await position(), [x, y - 24])
    await dialog.press(modifier + '+ArrowDown')
    // CHECK path-mid-plan-down
    assert.deepEqual(await position(), [x, y])
    await dialog.press(modifier + '+ArrowLeft')
    await dialog.press(modifier + '+Home')
    // CHECK path-mid-plan-home
    assert.deepEqual(await position(), [x, y])
    assert.ok(
      await p
        .locator('.plan-layer')
        .evaluate((el) => !el.style.getPropertyValue('--plan-x') && !el.style.getPropertyValue('--plan-y')),
    )
  }
})

test('本地模型预选可自动撤销 Fast，在只读中也生效，显式应用时按初始档位判断是清空还是省略', async (t) => {
  const p = await component(t)
  const bind = async (serviceTier) => {
    await p.evaluate(async (serviceTier) => {
      window.saved = []
      await window.mount('ModelPermissionsDialog.vue', {
        thread: { id: 'sample', needsAttention: false, model: 'm1', serviceTier },
        canChange: true,
        readModels: async () => ({
          items: [
            { model: 'm1', serviceTiers: [{ id: 'priority', name: 'Fast' }] },
            { model: 'm2', serviceTiers: [] },
          ],
        }),
        readProfiles: async () => ({ items: [], current: null }),
        applySettings: async (fields) => window.saved.push(fields),
      })
    }, serviceTier)
  }
  const model = p.locator('.model-permissions-dialog select').first()
  const fast = p.getByRole('switch', { name: 'Fast' })
  const submit = button(p, '应用模型')
  const saves = () => p.evaluate(() => window.saved)
  await bind('priority')
  assert.equal(await fast.getAttribute('aria-checked'), 'true')
  await patch(p, { canChange: false })
  assert.ok(await fast.isDisabled())
  await model.selectOption('')
  // CHECK path-mid-fast-clear-picker
  assert.equal(await fast.getAttribute('aria-checked'), 'false')
  assert.ok(await submit.isDisabled())
  await model.selectOption('m1')
  // CHECK path-mid-fast-picker-back
  assert.equal(await fast.getAttribute('aria-checked'), 'false')
  assert.ok(await submit.isDisabled())
  assert.deepEqual(await saves(), [])
  await patch(p, { canChange: true })
  await submit.click()
  // CHECK path-mid-fast-picker-submit
  assert.deepEqual(await saves(), [{ kind: 'settings', model: 'm1', serviceTier: null }])
  await bind(null)
  await fast.click()
  assert.equal(await fast.getAttribute('aria-checked'), 'true')
  await model.selectOption('m2')
  // CHECK path-mid-fast-drop
  assert.equal(await fast.getAttribute('aria-checked'), 'false')
  assert.ok(await fast.isDisabled())
  await submit.click()
  // CHECK path-mid-fast-omit
  assert.deepEqual(await saves(), [{ kind: 'settings', model: 'm2' }])
})

test('宽表阅读层反向 Tab 仍可操作工作台，会话状态变化不关闭快照', () =>
  whileActive(async ({ page: p, open, chat, commandWrites }) => {
    await p.setViewportSize({ width: 880, height: 860 })
    const line = (cell) => '|' + Array(32).fill(cell).join('|') + '|'
    const text = [line('标题'), line('---'), line('数据')].join('\n')
    await p.route('**/targets/east/threads/shared/transcript*', (r) =>
      r.fulfill({
        json: {
          targetId: 'east',
          threadId: 'shared',
          epoch: 'east-epoch',
          nextCursor: null,
          turns: [
            { id: 'example', status: 'completed', items: [{ type: 'agentMessage', id: 'reply', text }] },
          ],
        },
      }),
    )
    await open()
    const fold = p.locator('.session-status-bar .status-fold')
    await fold.waitFor()
    await p.locator('.composer-stop:enabled').waitFor()
    const opener = button(chat, '阅读表格')
    await opener.press('Enter')
    const viewer = p.locator('.table-reader')
    const closer = button(viewer, '关闭表格阅读')
    await closer.waitFor()
    assert.ok(await focused(closer))
    await p.keyboard.press('Shift+Tab')
    // CHECK path-mid-table-tab-back
    assert.ok(await focused(fold))
    await p.keyboard.press('Enter')
    // CHECK path-mid-table-status-open
    assert.equal(await fold.getAttribute('aria-expanded'), 'true')
    assert.ok(await viewer.isVisible())
    await p.keyboard.press('Space')
    // CHECK path-mid-table-status-close
    assert.equal(await fold.getAttribute('aria-expanded'), 'false')
    await p.keyboard.press('Escape')
    // CHECK path-mid-table-external-stop
    assert.equal(await stopPrompt(p).count(), 0)
    // CHECK path-mid-table-external-escape
    assert.ok(await viewer.isVisible())
    assert.equal(commandWrites.length, 0)
    await p.keyboard.press('Tab')
    // CHECK path-mid-table-tab-forward
    assert.ok(await focused(closer))
    await p.keyboard.press('Escape')
    await viewer.waitFor({ state: 'hidden' })
    assert.ok(await focused(opener))
  }))
