import { active, assert, button, focused, component, field, test } from './harness.mjs'
import { phone, tick } from './workbench.mjs'

async function setup(t, options = {}) {
  const p = await component(t, options)
  await p.evaluate(async () => {
    document.getElementById('app').classList.add('composer')
    window.reads = []
    await window.mount(
      'ComposerInput.vue',
      {
        modelValue: '原稿',
        templates: [],
        disabled: false,
        canPasteFiles: true,
        inputHistory: ['较新', '较旧'],
        hasOlderInputs: true,
        placeholder: '输入',
        canSendTemplate: false,
        'onUpdate:modelValue': (v) => {
          window.props.modelValue = v
        },
        loadInputHistory: (list, signal) => new Promise((resolve) => reads.push({ list, signal, resolve })),
      },
      {},
      ['pasteFiles'],
    )
  })
  return {
    p,
    input: field(p, '会话消息输入'),
    prev: button(p, '上一条历史输入'),
    next: button(p, '下一条历史输入'),
  }
}

test('W15 原生 Ctrl+V 选区替换和撤销，Meta+V 与系统菜单产生的纯文本事件放行', async (t) => {
  const { p, input } = await setup(t, phone)
  await input.focus()
  await input.evaluate(async (el) => {
    window.handled = []
    document.addEventListener('paste', (e) =>
      handled.push([e.clipboardData.getData('text/plain'), e.defaultPrevented]),
    )
    await navigator.clipboard.writeText('桌面示例')
    el.setSelectionRange(0, 1)
  })
  await input.press('Control+v')
  // CHECK proof-mid-native-paste
  assert.equal(await input.inputValue(), '桌面示例稿')
  await input.press('Control+z')
  assert.equal(await input.inputValue(), '原稿')
  // The Linux fixture does not provide the macOS or mobile OS menu. Simulate the
  // paste event delivered to the page after each respective platform gesture.
  for (const source of ['键盘示例', '菜单示例']) {
    if (source === '键盘示例') await input.press('Meta+v')
    else await input.dispatchEvent('contextmenu', { bubbles: true, cancelable: true, pointerType: 'touch' })
    const passed = await input.evaluate((el, value) => {
      const data = new DataTransfer()
      data.setData('text/plain', value)
      return el.dispatchEvent(
        new ClipboardEvent('paste', { clipboardData: data, cancelable: true, bubbles: true }),
      )
    }, source)
    // CHECK proof-mid-paste-event
    assert.ok(passed)
    assert.deepEqual(await p.evaluate(() => handled.at(-1)), [source, false])
    assert.deepEqual(await p.evaluate(() => window.calls), [])
  }
})

test('W15 两个历史箭头在宽度阈值内显示且按下不抢焦点，历史计数在宽屏播报', async (t) => {
  const { p, input, prev, next } = await setup(t, { viewport: { width: 761, height: 600 } })
  assert.ok(await prev.isHidden())
  await p.setViewportSize({ width: 760, height: 600 })
  await prev.waitFor()
  const buttons = p.locator('.input-history-button')
  const geometry = await buttons.evaluateAll((els) =>
    els.map((el) => {
      const { x, y, width, height } = el.getBoundingClientRect()
      return [x, y, width, height, getComputedStyle(el).color]
    }),
  )
  // CHECK proof-mid-arrow-width
  assert.deepEqual(
    geometry.map((row) => row.slice(2, 4)),
    [
      [28, 28],
      [28, 28],
    ],
  )
  assert.equal(geometry[0][0], geometry[1][0])
  assert.ok(geometry[1][1] > geometry[0][1])
  assert.notEqual(geometry[0][4], geometry[1][4])
  await input.focus()
  for (const [control, expected] of [
    [prev, '较新'],
    [next, '原稿'],
  ]) {
    await control.hover()
    await p.mouse.down()
    await tick(p)
    // CHECK proof-mid-arrow-focus
    assert.ok(await focused(input))
    await p.mouse.up()
    assert.equal(await input.inputValue(), expected)
    await active(input)
  }
  await p.setViewportSize({ width: 1150, height: 700 })
  const count = p.locator('.composer .draft-count')
  for (const expected of ['历史 1/2', '历史 2/2']) {
    await input.press('ArrowUp')
    // CHECK proof-mid-arrow-count
    assert.equal(await count.innerText(), expected)
    assert.equal(await count.getAttribute('aria-live'), 'polite')
    assert.ok(await count.isVisible())
  }
})

test('W15 有两条本地快照时，中止更早输入读取分别恢复较新一条或原稿与选区', async (t) => {
  const { p, input, prev, next } = await setup(t, phone)
  for (const reason of ['ArrowDown', '轻触下一条', 'Escape', '替换']) {
    await input.fill('原稿')
    await input.evaluate((el) => el.setSelectionRange(0, 2, 'backward'))
    await prev.tap()
    await input.press('ArrowUp')
    assert.equal(await input.inputValue(), '较旧')
    await input.press('ArrowUp')
    await p.getByText('正在读取历史输入…').waitFor()
    if (reason === '轻触下一条') await next.tap()
    else if (reason === '替换')
      await p.evaluate(() => {
        window.props.modelValue = '外部草稿'
      })
    else await input.press(reason)
    await tick(p)
    const aborted = await p.evaluate(() => {
      const request = reads.at(-1)
      request.resolve(['晚到回复'])
      return request.signal.aborted
    })
    await tick(p)
    // CHECK proof-mid-recall-back
    assert.ok(aborted, reason)
    assert.equal(
      await input.inputValue(),
      reason === 'Escape' ? '原稿' : reason === '替换' ? '外部草稿' : '较新',
    )
    if (reason === '替换') {
      await input.press('Escape')
      // CHECK proof-mid-recall-external
      assert.equal(await input.inputValue(), '外部草稿')
    } else {
      if (reason !== 'Escape') await next.tap()
      // CHECK proof-mid-recall-original
      assert.deepEqual(
        await input.evaluate((el) => [el.value, el.selectionStart, el.selectionEnd, el.selectionDirection]),
        ['原稿', 0, 2, 'backward'],
      )
    }
    assert.ok(await next.isDisabled())
  }
})

test('W15 工作台收到删除、账号切换、登录失效或卸载后，活动和暂存内容均按实际作用域清退', async (t) => {
  const p = await component(t)
  await p.route('**/api/v2/appearance', (r) => r.fulfill({ json: { revision: 0, settings: null } }))
  for (const event of ['delete', 'account', 'expire', 'unmount']) {
    const result = await p.evaluate(async (action) => {
      await window.mount(
        'workspace/SessionWorkspace.vue',
        {
          identity: { principalId: 'fixture', workspaceId: 'space', deviceId: 'client' },
          manageThreads: true,
          deleteThreads: true,
          identityCurrent: (_, signal) => !signal?.aborted,
          identityWriteReady: () => true,
          verifySensitive: async () => true,
          revalidateRecovery: async () => true,
          adapter: {
            listEnvironments: async () => [],
            subscribe: () => ({ close() {}, selectTranscript() {} }),
            readPreferences: async (s) => ({
              ...s,
              scope: 'account',
              revision: 1,
              writable: false,
              data: { seen: {}, manualOrder: [], pins: [] },
            }),
          },
        },
        {},
        ['expired'],
      )
      await new Promise(requestAnimationFrame)
      const w = window.mountedApp._instance.subTree.component.setupState
      const d = w.drafts
      const sample = { target: 'sample', epoch: 'next', threadId: 'deleted' }
      const other = { target: 'other', epoch: 'next', threadId: 'deleted' }
      await w.prefs.pull(other)
      await w.prefs.pull(sample)
      if (w.prefs.accountScope(sample) !== 'account') throw Error('未建立模拟账号范围')
      w.observeInputAccount(sample, 'account')
      d.updateDraft('sample', 'prior', 'deleted', '上次输入')
      d.observeAccount({ ...sample, epoch: 'prior' }, 'account')
      d.prune({ sample: { epoch: 'next', revision: 1 } }, new Set(['sample', 'other']))
      const recovering = d.recoverable(sample)
      d.updateDraft('sample', 'next', 'deleted', '本次输入')
      d.updateImages('sample', 'next', 'deleted', ['合成图像'])
      d.updateFiles('sample', 'next', 'deleted', [{ name: 'sample.txt', content: '合成文本' }])
      d.updateDraft('sample', 'next', 'sibling', '同目标')
      d.updateDraft('other', 'next', 'deleted', '异目标')
      const snapshot = d.freeze(sample)
      const before = [
        recovering,
        snapshot.text,
        snapshot.images.length,
        snapshot.files.length,
        d.recoverable(sample),
      ]
      if (action === 'delete') w.applyLifecycleResult(sample, 'delete')
      if (action === 'account') w.observeInputAccount(sample, 'other-account')
      if (action === 'expire') w.expire()
      if (action === 'unmount') window.mountedApp.unmount()
      return {
        before,
        after: [
          snapshot.restore(),
          d.draft(sample),
          d.recoverable(sample),
          d.draft({ ...sample, threadId: 'sibling' }),
          d.draft(other),
          d.hasDraft(),
        ],
      }
    }, event)
    // CHECK proof-mid-workspace-freeze
    assert.deepEqual(result.before, [true, '本次输入', 1, 1, true])
    if (event === 'delete') {
      // CHECK proof-mid-delete-draft
      assert.deepEqual(result.after, [false, '', false, '同目标', '异目标', true])
    } else if (event === 'account') {
      // CHECK proof-mid-account-draft
      assert.deepEqual(result.after, [false, '', false, '', '异目标', true])
    } else {
      // CHECK proof-mid-retire-draft
      assert.deepEqual(result.after, [false, '', false, '', '', false])
    }
  }
})
